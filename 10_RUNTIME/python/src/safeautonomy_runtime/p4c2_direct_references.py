"""P4-C2 stage 2: exact host-scoped canonical section/index reads.

Only host-internal functions. The model's request is never trusted as an
entitlement: a separate native host gate must supply the exact admitted ID
or domain after verifying ORIGINAL authenticated user input. Neither
operation delivers a whole emergency bundle or creates execution authority.
"""
from __future__ import annotations
from typing import Any
from safeautonomy_runtime.canonical_io import digest, open_regular, require, strict_json
from safeautonomy_runtime.context_policy import ROUTE_PATH, load_task_route
from safeautonomy_runtime.context_plane import _read_snapshot, _detail_from_snapshot

NO_EFFECT = {
    "authority_effect": "none",
    "execution_authorized": False,
    "changed": "nothing",
    "original_action_coverage_verified": False,
}

def _exact_request(value: object) -> tuple[str, str]:
    require(type(value) is dict, "invalid direct-reference request", "scope_violation")
    mode = value.get("mode")
    if mode == "section":
        require(set(value) == {"mode", "section_id"}
                and type(value.get("section_id")) is str
                and bool(value["section_id"]),
                "invalid canonical section request", "scope_violation")
        return mode, value["section_id"]
    if mode == "index":
        require(set(value) == {"mode", "domain"}
                and type(value.get("domain")) is str
                and bool(value["domain"]),
                "invalid canonical index request", "scope_violation")
        return mode, value["domain"]
    require(False, "unsupported direct-reference mode", "scope_violation")
    raise AssertionError("unreachable")

def _policy(authority_root: str) -> tuple[dict[str, Any], bytes]:
    raw = open_regular(authority_root, ROUTE_PATH)
    from safeautonomy_runtime.context_policy import validate_policy
    policy = validate_policy(strict_json(raw))
    require(policy["schema_version"] == 4,
            "direct reference registry schema inactive", "stale_policy")
    return policy, raw

def resolve_direct_reference(
    authority_root: str,
    request: object,
    *,
    host_admitted_section_id: str | None = None,
    host_admitted_domain: str | None = None,
) -> dict[str, Any]:
    """Host-owned exact selector, never registered directly as a model tool.

    The host_admitted values are trusted adapter-only arguments, not
    model inputs; the model may submit only {mode, section_id} or
    {mode, domain}. This is not independent host admission proof.
    """
    mode, query = _exact_request(request)
    policy, policy_raw = _policy(authority_root)
    records = policy["direct_references"]
    policy_sha = digest(policy_raw)

    if mode == "index":
        require(type(host_admitted_domain) is str
                and host_admitted_domain == query
                and host_admitted_section_id is None,
                "canonical index native intent absent", "scope_violation")
        allowed = [key for key, value in sorted(records.items())
                   if value["domain"] == query]
        require(bool(allowed), "unregistered reference domain", "scope_violation")
        require(digest(open_regular(authority_root, ROUTE_PATH)) == policy_sha,
                "reference policy changed during index", "stale_policy")
        return {
            "status": "ok", "mode": "index", "domain": query,
            "selection_basis": "host_registered_direct_reference",
            "route_policy_sha256": policy_sha,
            "source_granularity": "identifiers",
            "identifiers": allowed, "identifier_count": len(allowed),
            "source_read_complete": False,
            "mandatory_owners_delivered": False,
            "canonical_delivery_complete": False,
            "model_delivery_verified": False, "text": None,
            **NO_EFFECT,
        }

    require(type(host_admitted_section_id) is str
            and host_admitted_section_id == query
            and host_admitted_domain is None,
            "canonical section native intent absent", "scope_violation")
    record = records.get(query)
    require(type(record) is dict, "unregistered direct-reference section",
            "scope_violation")
    path, heading, task = record["owner"], record["heading"], record["task"]
    require(record["domain"] != "emergency"
            and task != "emergency_safety_decision"
            and path != "00_SYSTEM/EMERGENCY_PROTOCOL.md",
            "emergency source is not directly readable", "scope_violation")
    loaded = load_task_route(authority_root, task)
    roles = strict_json(loaded.route_bytes)["owner_roles"]
    require(path in roles
            and roles[path]["role"] == "canonical_reference"
            and path in (*loaded.route.required_reads, *loaded.route.detail_reads),
            "unadmitted direct-reference owner", "scope_violation")
    snap = _read_snapshot(authority_root, task)
    section = _detail_from_snapshot(snap, task=task, detail=query)
    require(section["path"] == path and section["heading"] == heading
            and section["complete"] is True and section["delivered"] is True,
            "direct-reference source mismatch", "stale_policy")
    owner_bytes = open_regular(authority_root, path)
    require(digest(owner_bytes) == section["owner_sha256"],
            "whole owner changed during direct reference delivery", "stale_policy")
    require(digest(open_regular(authority_root, ROUTE_PATH)) == policy_sha,
            "direct-reference registry changed during read", "stale_policy")
    return {
        "status": "ok", "mode": "section", "section_id": query,
        "domain": record["domain"],
        "selection_basis": "host_admitted_direct_reference_exact",
        "route_policy_sha256": policy_sha,
        "owner_path": path, "owner_role": roles[path]["role"],
        "owner_sha256": section["owner_sha256"],
        "owner_total_bytes": len(owner_bytes),
        "heading": heading,
        "section_bytes": section["delivered_bytes"],
        "section_sha256": section["detail_sha256"],
        "text": section["text"],
        "source_granularity": "section",
        "source_read_complete": True,
        "mandatory_owners_delivered": False,
        "canonical_delivery_complete": False,
        "model_delivery_verified": False,
        "transport_status": "host_full_section_prepared_not_emitted",
        **NO_EFFECT,
    }
