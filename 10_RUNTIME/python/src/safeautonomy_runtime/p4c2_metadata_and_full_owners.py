"""Safe Autonomy P4-C2 stage 1: host-only plan and complete task owner reads.

This is an isolated Python runtime candidate. It does NOT register a model tool,
does NOT add execution authority, and does NOT mark user-visible delivery complete.
P4-C2 transport and final host binding must be integrated before release.
"""
from __future__ import annotations
from typing import Any

from safeautonomy_runtime.canonical_io import (
    ContextDenied, canonical_json, digest, open_regular, require, strict_json,
)
from safeautonomy_runtime.context_policy import ROUTE_PATH, load_task_route
from safeautonomy_runtime.context_plane import _read_snapshot

NO_AUTHORITY = {
    "authority_effect": "none",
    "execution_authorized": False,
    "changed": "nothing",
    "original_action_coverage_verified": False,
}
EMERGENCY_TASK = "emergency_safety_decision"


def _request(request: object) -> tuple[str, str]:
    require(type(request) is dict, "request must be strict object", "scope_violation")
    mode = request.get("mode")
    require(mode in ("plan", "task_context")
            and set(request) == {"mode", "task"}
            and type(request["task"]) is str
            and bool(request["task"]),
            "unsupported or mixed P4-C2 request", "scope_violation")
    return mode, request["task"]


def _role_registry(loaded: Any) -> dict[str, Any]:
    raw = strict_json(loaded.route_bytes)
    require(raw["schema_version"] == 4 and isinstance(raw["owner_roles"], dict),
            "stale owner policy", "stale_policy")
    return raw["owner_roles"]


def resolve_prepared(
    authority_root: str,
    request: object,
) -> dict[str, Any]:
    """Exact internal data, never model-trust or execution permission."""
    mode, task = _request(request)
    # Plan MUST NOT read full mandatory task bodies as an answer. The strict
    # v3 policy loader validates registered owner roles without exposing text.
    if mode == "plan":
        loaded = load_task_route(authority_root, task)
        route = loaded.route
        roles = _role_registry(loaded)
        required = list(route.required_reads)
        optional = [path for path in route.detail_reads if path not in required]
        # No path controlled by the model; all are from the host policy.
        require(all(path in roles for path in required + optional),
                "owner role missing", "stale_policy")
        require(digest(open_regular(authority_root, ROUTE_PATH)) == loaded.route_sha256,
                "policy changed during plan", "stale_policy")
        return {
            "status": "ok", "mode": "plan", "task": task,
            "source_granularity": "metadata",
            "selection_basis": "host_policy_task_exact",
            "route_policy_sha256": loaded.route_sha256,
            "required_owner_paths": required,
            "required_owner_count": len(required),
            "optional_owner_paths": optional,
            "owner_roles": {
                path: roles[path]["role"] for path in required + optional
            },
            "forbidden_effects": list(loaded.forbidden_effects),
            "forbidden_actions": list(route.forbidden_actions),
            "source_read_complete": False,
            "mandatory_owners_delivered": False,
            "canonical_delivery_complete": False,
            "text": None,
            "model_delivery_verified": False,
            **NO_AUTHORITY,
        }

    # An ordinary task_context must never serve the emergency-only package.
    require(task != EMERGENCY_TASK,
            "emergency requires its dedicated read-only activation",
            "scope_violation")
    loaded, owner_data, hashes, snapshot, _ = _read_snapshot(
        authority_root, task
    )
    route = loaded.route
    roles = _role_registry(loaded)
    mandatory = list(route.required_reads)
    optional = [path for path in route.detail_reads if path not in mandatory]
    require(len(mandatory) == len(set(mandatory)),
            "duplicate required owner", "stale_policy")
    # Deliberately do NOT add optional source bodies or a fabricated fallback
    # for discussion_only. Canonical whole-owner bodies, no Kernel end trimming.
    all_sources = []
    for path in mandatory:
        require(path in owner_data and path in roles,
                "missing required owner", "stale_policy")
        body = owner_data[path]
        require(digest(body) == hashes[path],
                "owner source mismatch", "stale_policy")
        all_sources.append({
            "path": path,
            "role": roles[path]["role"],
            "sha256": hashes[path],
            "bytes": len(body),
            "text": body.decode("utf-8"),
            "granularity": "full_owner",
            "source_read_complete": True,
        })
    # Snapshot verified again at the end, including owners not selected.
    require(digest(open_regular(authority_root, ROUTE_PATH)) == loaded.route_sha256,
            "policy changed before packet return", "stale_policy")
    for path, expected in loaded.owner_role_hashes:
        require(digest(open_regular(authority_root, path)) == expected,
                "registered owner changed before packet return", "stale_policy")
    final_snapshot = digest(canonical_json({
        "policy": loaded.route_sha256,
        "registered_roles": dict(loaded.owner_role_hashes),
        "mandatory": [(item["path"], item["sha256"]) for item in all_sources],
    }))
    require(bool(final_snapshot) and bool(snapshot),
            "source snapshot unavailable", "stale_policy")
    return {
        "status": "ok", "mode": "task_context", "task": task,
        "source_granularity": "full_owners" if all_sources else "no_context_required",
        "selection_basis": "host_policy_required_reads_exact",
        "route_policy_sha256": loaded.route_sha256,
        "source_snapshot_sha256": final_snapshot,
        "required_owner_paths": mandatory,
        "required_owner_count": len(mandatory),
        "optional_owner_paths": optional,
        "optional_text_delivered": False,
        "full_owner_sources": all_sources,
        "full_owner_count": len(all_sources),
        "source_total_bytes": sum(x["bytes"] for x in all_sources),
        "source_read_complete": True,
        # Full internal packet is NOT proof the model received every page.
        "mandatory_owners_delivered": False,
        "canonical_delivery_complete": False,
        "model_delivery_verified": False,
        "transport_status": "host_full_packet_prepared_not_emitted",
        **NO_AUTHORITY,
    }
