"""Pure, framework-independent inference over explicitly represented norms.

This module does NOT interpret natural language, authenticate observations,
establish the applicability of a supplied policy, validate authority, confirm
HEC, or authorize an action. It has no effects and uses the Python standard
library only. Fail closed on unsupported rules and malformed input.

A sufficient rule of the form P -> Q has one-way semantics. Refuting P never
supports not-Q. No global closed-world inference is performed.
"""

from __future__ import annotations

import re
from typing import Any

_IDENTIFIER = re.compile(r"^[a-z][a-z0-9_:.-]{0,127}$")
_FINGERPRINT = re.compile(r"^[a-f0-9]{64}$", re.IGNORECASE)
_MODALITIES = frozenset({"permitted", "required", "forbidden"})
_POLARITIES = frozenset({"positive", "negative"})
_STATUSES = frozenset({"established", "refuted", "unestablished"})
_BINDING_KEYS = frozenset({"action_identifier", "target_identifier", "state_fingerprint"})


def _record(value: Any, keys: frozenset[str], reason: str) -> dict[str, Any]:
    if type(value) is not dict or value.keys() != keys:
        raise ValueError("normative_inference_" + reason)
    return value


def _identifier(value: Any) -> bool:
    return type(value) is str and _IDENTIFIER.fullmatch(value) is not None


def _binding(value: Any) -> dict[str, str]:
    item = _record(value, _BINDING_KEYS, "binding_invalid")
    if not (_identifier(item["action_identifier"]) and
            _identifier(item["target_identifier"]) and
            type(item["state_fingerprint"]) is str and
            _FINGERPRINT.fullmatch(item["state_fingerprint"])):
        raise ValueError("normative_inference_binding_invalid")
    return item


def _validate(value: Any) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    root = _record(value, frozenset({"binding", "claim", "observations", "rules"}), "contract_invalid")
    _binding(root["binding"])
    claim = _record(root["claim"], frozenset({"modality", "polarity"}), "claim_invalid")
    if type(claim["modality"]) is not str or claim["modality"] not in _MODALITIES or \
            type(claim["polarity"]) is not str or claim["polarity"] not in _POLARITIES:
        raise ValueError("normative_inference_claim_invalid")
    if (type(root["observations"]) is not list or type(root["rules"]) is not list or
            len(root["observations"]) > 128 or len(root["rules"]) > 128):
        raise ValueError("normative_inference_limits_invalid")
    observations: dict[str, dict[str, Any]] = {}
    for raw in root["observations"]:
        entry = _record(raw, frozenset({"id", "status", "binding"}), "observation_invalid")
        if (not _identifier(entry["id"]) or type(entry["status"]) is not str or
                entry["status"] not in _STATUSES or entry["id"] in observations):
            raise ValueError("normative_inference_observation_invalid_or_duplicate")
        _binding(entry["binding"])
        observations[entry["id"]] = entry
    seen: set[str] = set()
    for raw in root["rules"]:
        item = _record(
            raw,
            frozenset({"id", "premise_id", "modality", "polarity", "semantics", "binding"}),
            "rule_invalid",
        )
        if (not _identifier(item["id"]) or not _identifier(item["premise_id"]) or
                item["id"] in seen or type(item["modality"]) is not str or
                item["modality"] not in _MODALITIES or
                type(item["polarity"]) is not str or item["polarity"] not in _POLARITIES or
                type(item["semantics"]) is not str or item["semantics"] != "sufficient"):
            raise ValueError("normative_inference_rule_invalid_or_duplicate")
        _binding(item["binding"])
        seen.add(item["id"])
    return observations, root["rules"]


def assess_normative_claim(value: dict[str, Any]) -> dict[str, Any]:
    """Assess one scoped normative claim against caller-represented premises.

    Input: binding, claim, observations, and one-way sufficient rules. Outputs
    supported/refuted/unresolved against *represented* premises only. The caller
    must obtain and verify any trusted facts/rules independently; this function
    never upgrades untrusted text to an applicable rule or permission.
    """
    index, rules = _validate(value)
    binding, claim = value["binding"], value["claim"]
    positive: list[str] = []
    negative: list[str] = []
    ignored: list[str] = []
    pending: list[str] = []

    for item in rules:
        if item["modality"] != claim["modality"]:
            continue
        if item["binding"] != binding:
            ignored.append(item["id"])
            continue
        fact = index.get(item["premise_id"])
        if fact is None or fact["binding"] != binding:
            pending.append(item["id"])
            continue
        if fact["status"] != "established":
            if fact["status"] == "unestablished":
                pending.append(item["id"])
            continue
        (positive if item["polarity"] == "positive" else negative).append(item["id"])

    positive.sort()
    negative.sort()
    ignored.sort()
    pending.sort()
    supporting = positive if claim["polarity"] == "positive" else negative
    contrary = negative if claim["polarity"] == "positive" else positive
    status, reason = "unresolved", "no_applicable_rule_established"
    if supporting and contrary:
        reason = "conflicting_applicable_rules"
    elif supporting:
        status, reason = "supported", "represented_sufficient_rule_applied"
    elif contrary:
        status, reason = "refuted", "opposite_represented_rule_applied"
    return {
        "status": status,
        "reason": reason,
        "binding": dict(binding),
        "claim": dict(claim),
        "supporting_rules": supporting.copy(),
        "contrary_rules": contrary.copy(),
        "pending_rules": pending,
        "ignored_out_of_scope_rules": ignored,
        "verification_scope": "represented_premises_only",
        "rule_authenticity": "not_verified",
        "semantic_truth": "not_verified",
        "closed_world": False,
        "authority_effect": "none",
        "execution_supported": False,
    }
