"""Policy-scoped canonical Context Plane for SafeAutonomy Runtime v3.

Delivers the complete declared kernel of the task's primary owner, or the
complete owner when a semantic kernel boundary is absent. No arbitrary
byte-limited prefix substitutes for canonical source. Other permitted owners
are authenticated for provenance, but not automatically loaded as text.
Exact canonical details remain on-demand. Independent execution checks are
separate from delivery, which grants no authority or execution.
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from safeautonomy_runtime.canonical_io import (
    ContextDenied,
    canonical_json,
    digest,
    heading_sections,
    open_regular,
    reject_secret_like,
    require,
)
from safeautonomy_runtime.context_policy import (
    ROUTE_PATH,
    load_task_route,
)
from safeautonomy_runtime.execution_request import ActionMetadata
from safeautonomy_runtime.proof_requirements import determine_proof_requirements


DETAIL_RE = re.compile(r"^[a-z][a-z0-9_.]*$")


def _detail_slug(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    require(bool(normalized), "invalid canonical detail identifier")
    return normalized


def _owner_prefix(path: str) -> str:
    stem = Path(path).stem
    if stem == "EMERGENCY_PROTOCOL":
        return "emergency"
    if stem == "APPROVAL_SCOPE_AND_RECEIPT":
        return "approval"
    if stem == "SOURCE_OF_TRUTH":
        return "source"
    return _detail_slug(stem)


def _detail_catalog(
    owner_data: dict[str, bytes],
) -> list[dict[str, Any]]:
    catalog: list[dict[str, Any]] = []
    seen: set[str] = set()

    for path, data in owner_data.items():
        prefix = _owner_prefix(path)
        for section in heading_sections(data):
            heading = section["heading"]
            title = heading.split(" ", 1)[1]
            detail = f"{prefix}.{_detail_slug(title)}"

            require(
                detail not in seen,
                "duplicate canonical detail identifier",
                "stale_policy",
            )
            seen.add(detail)
            catalog.append(
                {
                    "detail": detail,
                    "path": path,
                    "heading": heading,
                    "bytes": section["bytes"],
                }
            )

    return catalog


def _read_snapshot(
    authority_root: str,
    task: str,
) -> tuple[Any, dict[str, bytes], dict[str, str], str, list[dict[str, Any]]]:
    loaded = load_task_route(authority_root, task)
    route = loaded.route

    owner_paths = tuple(dict.fromkeys(
        (*route.required_reads, *route.detail_reads)
    ))
    owner_data = {
        path: open_regular(authority_root, path)
        for path in owner_paths
    }

    role_hashes = dict(loaded.owner_role_hashes)
    # The actual bytes selected for a route must be the same bytes whose
    # metadata was admitted. This blocks source changes after validation.
    for path, data in owner_data.items():
        require(digest(data) == role_hashes.get(path),
                "owner changed after role validation", "stale_policy")
        reject_secret_like(data)

    owner_hashes = {
        path: digest(data)
        for path, data in owner_data.items()
    }
    snapshot_sha256 = digest(
        canonical_json(
            {
                "route_sha256": loaded.route_sha256,
                "owners": owner_hashes,
            }
        )
    )
    catalog = _detail_catalog(owner_data)

    # Re-read route and all owners before returning any canonical text.
    require(
        digest(open_regular(authority_root, ROUTE_PATH))
        == loaded.route_sha256,
        "canonical route changed during context delivery",
        "stale_policy",
    )
    # Revalidate all 12 registered source revisions, including owners
    # outside this one task. The role-set is an indivisible policy snapshot.
    for path, expected in loaded.owner_role_hashes:
        require(
            digest(open_regular(authority_root, path)) == expected,
            "canonical owner role snapshot changed during delivery",
            "stale_policy",
        )

    return loaded, owner_data, owner_hashes, snapshot_sha256, catalog


def deliver_kernel(
    authority_root: str,
    *,
    task: str,
) -> dict[str, Any]:
    """Deliver complete declared kernel or full owner when no boundary exists."""

    loaded, owner_data, owner_hashes, snapshot_sha256, catalog = _read_snapshot(
        authority_root,
        task,
    )
    route = loaded.route

    # This canonical route intentionally has no owner reads. Its absence of
    # context is a valid route result, not stale policy or permission to preload.
    if task == "discussion_only" and not route.required_reads and not route.detail_reads:
        return {
            "task": task,
            "delivery": "no_context_required",
            "primary_owner": route.primary_owner,
            "route_sha256": loaded.route_sha256,
            "authority_snapshot_sha256": snapshot_sha256,
            "owner_sha256": None,
            "forbidden_effects": list(loaded.forbidden_effects),
            "forbidden_actions": list(route.forbidden_actions),
            "note": route.note,
            "kernel": {"delivered": False, "delivered_bytes": 0, "complete": True, "text": ""},
            "required_owner_paths": [],
            "detail_count": 0,
            "authority_effect": "none",
            "meaning": (
                "This discussion route requires no owner context: kernel.delivered=false and "
                "kernel.complete=true mean no context is required, not that any owner was read. "
                "Use supplied material only; "
                "do not search for or preload owners as a fallback. A successful route response "
                "does not authorize workspace inspection or execution."
            ),
        }

    require(
        route.primary_owner in owner_data,
        "primary owner is outside canonical route",
        "stale_policy",
    )

    owner_bytes = owner_data[route.primary_owner]
    marker = b"Kernel end."
    marker_position = owner_bytes.find(marker)
    declared_end = marker_position + len(marker) if marker_position >= 0 else None
    # A declared Kernel end. is a semantic boundary, not a text-capacity limit.
    payload = owner_bytes[:declared_end] if declared_end is not None else owner_bytes
    page = {"text": payload.decode("utf-8"),
            "delivered_bytes": len(payload), "complete": True}

    return {
        "task": task,
        "delivery": "primary_owner_kernel",
        "primary_owner": route.primary_owner,
        "route_sha256": loaded.route_sha256,
        "authority_snapshot_sha256": snapshot_sha256,
        "owner_sha256": owner_hashes[route.primary_owner],
        "forbidden_effects": list(loaded.forbidden_effects),
        "forbidden_actions": list(route.forbidden_actions),
        "note": route.note,
        "kernel": {
            "delivered": True,
            "delivered_bytes": page["delivered_bytes"],
            "complete": page["complete"],
            "text": page["text"],
        },
        "required_owner_paths": list(route.required_reads),
        "kernel_contract": {
            "role": "complete_declared_kernel_or_full_owner",
            "boundary": "kernel_end_marker_or_full_owner",
            "continuation": "targeted_detail_on_request",
            "catalog_fallback": "identifiers_only_for_concrete_unresolved_question",
            "stop_when_resolved": True,
        },
        "detail_count": len(catalog),
        "detail_policy": (
            "The primary-owner kernel is complete within its declared Kernel end. "
            "boundary, or the full owner is delivered when that marker is absent. "
            "Other authorized canonical owners and sections remain available as exact "
            "details on demand. If the detail identifier is unknown, request an "
            "identifiers-only catalog for the concrete question, never walk it. "
            "Independent execution checks are separate from context delivery. "
            "Delivery grants no authority or independent evidence verification."
        ),
        "authority_effect": "none",
        "meaning": (
            "Primary-owner working context only. kernel.complete=true means "
            "a declared Kernel end. scope, if present, was delivered in full; "
            "without it the full primary owner was delivered. Other owners are "
            "provenance and targeted-detail sources, not automatically delivered. "
            "No byte-limited prefix is substituted."
        ),

    }


def _detail_from_snapshot(
    snapshot: tuple[Any, dict[str, bytes], dict[str, str], str, list[dict[str, Any]]],
    *,
    task: str,
    detail: str,
) -> dict[str, Any]:
    """Deliver one exact canonical section for a concrete unresolved question."""

    require(
        isinstance(detail, str) and DETAIL_RE.fullmatch(detail) is not None,
        "invalid canonical detail",
    )

    loaded, owner_data, owner_hashes, snapshot_sha256, catalog = snapshot

    matches = [item for item in catalog if item["detail"] == detail]
    require(
        len(matches) == 1,
        "detail is outside canonical task catalog",
        "scope_violation",
    )

    selected = matches[0]
    sections = heading_sections(owner_data[selected["path"]])
    section_matches = [
        section
        for section in sections
        if section["heading"] == selected["heading"]
    ]
    require(
        len(section_matches) == 1,
        "canonical detail mapping is ambiguous",
        "stale_policy",
    )

    text = section_matches[0]["text"]
    encoded = text.encode("utf-8")

    return {
        "task": task,
        "detail": detail,
        "path": selected["path"],
        "heading": selected["heading"],
        "route_sha256": loaded.route_sha256,
        "authority_snapshot_sha256": snapshot_sha256,
        "owner_sha256": owner_hashes[selected["path"]],
        "detail_sha256": digest(encoded),
        "coverage": "canonical_detail_section",
        "delivered": True,
        "delivered_bytes": len(encoded),
        "complete": True,
        "text": text,
        "authority_effect": "none",
        "meaning": (
            "Exact canonical detail for a concrete open question; delivery "
            "grants no authority."
        ),
    }



def deliver_detail(authority_root: str, *, task: str, detail: str) -> dict[str, Any]:
    """Same standalone context-detail contract, validated against fresh sources."""
    return _detail_from_snapshot(_read_snapshot(authority_root, task), task=task, detail=detail)


def deliver_detail_bundle(
    authority_root: str,
    requests: list[tuple[str, str]],
) -> list[dict[str, Any]]:
    """One fresh canonical snapshot per task; no cross-invocation cache."""
    require(1 <= len(requests) <= 24, "context bundle size out of range")
    snapshots: dict[str, tuple[Any, dict[str, bytes], dict[str, str], str, list[dict[str, Any]]]] = {}
    owners: dict[str, str] = {}
    route_digest: str | None = None
    results: list[dict[str, Any]] = []
    for task, detail in requests:
        if task not in snapshots:
            snapshots[task] = _read_snapshot(authority_root, task)
        loaded, _, hashes, _, _ = snapshots[task]
        if route_digest is None:
            route_digest = loaded.route_sha256
        require(loaded.route_sha256 == route_digest,
                "canonical route changed during bundle", "stale_policy")
        for path, owner_hash in hashes.items():
            require(path not in owners or owners[path] == owner_hash,
                    "canonical owner changed between routes", "stale_policy")
            owners[path] = owner_hash
        results.append(_detail_from_snapshot(snapshots[task], task=task, detail=detail))
    # Verify the complete bundle once more after all details are assembled.
    require(route_digest is not None and digest(open_regular(authority_root, ROUTE_PATH)) == route_digest,
            "canonical route changed during bundle", "stale_policy")
    for path, expected in owners.items():
        require(digest(open_regular(authority_root, path)) == expected,
                "canonical owner changed during bundle", "stale_policy")
    for loaded, *_ in snapshots.values():
        for path, expected in loaded.owner_role_hashes:
            require(digest(open_regular(authority_root, path)) == expected,
                    "registered role owner changed during bundle", "stale_policy")
    return results

def deliver_catalog(
    authority_root: str,
    *,
    task: str,
) -> dict[str, Any]:
    """Return identifiers only, for recovery when the kernel names no route.

    This is a fallback routing surface, not a required step and not a reading
    queue.
    """

    loaded, _, _, snapshot_sha256, catalog = _read_snapshot(
        authority_root,
        task,
    )

    return {
        "task": task,
        "route_sha256": loaded.route_sha256,
        "authority_snapshot_sha256": snapshot_sha256,
        "details": [
            {
                "detail": item["detail"],
                "owner": item["path"],
                "heading": item["heading"],
            }
            for item in catalog
        ],
        "authority_effect": "none",
        "meaning": (
            "Fallback routing catalog only. Select only the detail matching the "
            "current unresolved non-proof question; never walk the catalog."
        ),
    }
