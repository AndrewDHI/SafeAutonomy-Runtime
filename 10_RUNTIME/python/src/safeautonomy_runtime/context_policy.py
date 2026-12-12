"""Canonical read-path policy support for SafeAutonomy Runtime v3.

The active OpenClaw SafeAutonomy workspace remains the authority source.
Runtime v3 validates and consumes the existing read-path policy without changing
its authority semantics.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from safeautonomy_runtime.canonical_io import (
    IDENTIFIER_RE,
    canonical_json,
    digest,
    open_regular,
    require,
    strict_json,
    validate_relative_path,
)


ROUTE_PATH = "00_SYSTEM/READ_PATH_POLICY.json"
POLICY_CONTRACT_ID = "safeautonomy.read_path_policy"
POLICY_SCHEMA_VERSION = 4


def _string_list(value: Any, label: str) -> tuple[str, ...]:
    require(
        isinstance(value, list)
        and all(
            isinstance(item, str)
            and item
            and item == item.strip()
            for item in value
        ),
        f"invalid {label}",
    )
    require(len(value) == len(set(value)), f"duplicate item in {label}")
    return tuple(value)


@dataclass(frozen=True, slots=True)
class TaskRoute:
    task: str
    primary_owner: str
    required_reads: tuple[str, ...]
    detail_reads: tuple[str, ...]
    forbidden_effect_groups: tuple[str, ...]
    forbidden_actions: tuple[str, ...]
    note: str


@dataclass(frozen=True, slots=True)
class LoadedTaskRoute:
    route: TaskRoute
    route_sha256: str
    route_bytes: bytes
    forbidden_effects: tuple[str, ...]
    owner_role_hashes: tuple[tuple[str, str], ...]


def validate_policy(value: dict[str, Any]) -> dict[str, Any]:
    expected = {
        "contract_id",
        "schema_version",
        "owner_status",
        "authority_scope",
        "runtime_authority_effect",
        "pass_grants_approval",
        "global_forbidden_effects",
        "effect_groups",
        "task_policies",
        "owner_roles",
        "direct_references",
    }
    require(set(value) == expected, "unsupported canonical policy fields")
    require(
        value["contract_id"] == POLICY_CONTRACT_ID,
        "unexpected canonical contract",
    )
    require(
        type(value["schema_version"]) is int
        and value["schema_version"] == POLICY_SCHEMA_VERSION,
        "unsupported canonical policy version",
        "stale_policy",
    )
    require(
        value["owner_status"] == "active_authority_by_topic",
        "canonical owner status is not active",
        "stale_policy",
    )
    require(
        value["runtime_authority_effect"] == "none"
        and value["pass_grants_approval"] is False,
        "canonical policy must not grant authority",
        "stale_policy",
    )

    globals_ = _string_list(
        value["global_forbidden_effects"],
        "global forbidden effects",
    )

    groups = value["effect_groups"]
    require(isinstance(groups, dict), "invalid effect groups")
    for name, members in groups.items():
        require(
            isinstance(name, str) and IDENTIFIER_RE.fullmatch(name) is not None,
            "invalid effect group name",
        )
        _string_list(members, f"effect group {name}")

    tasks = value["task_policies"]
    require(isinstance(tasks, dict) and bool(tasks), "invalid task policies")

    for task_name, task in tasks.items():
        require(
            isinstance(task_name, str)
            and IDENTIFIER_RE.fullmatch(task_name) is not None,
            "invalid task name",
        )
        require(isinstance(task, dict), "invalid task policy")

        base = {
            "primary_owner",
            "required_reads",
            "forbidden_effect_groups",
            "forbidden_actions",
            "note",
        }
        require(
            set(task) in {frozenset(base), frozenset(base | {"detail_reads"})},
            "invalid task policy fields",
        )

        primary = validate_relative_path(task["primary_owner"])
        reads = _string_list(task["required_reads"], "required reads")
        details = _string_list(task.get("detail_reads", []), "detail reads")

        for path in (*reads, *details):
            validate_relative_path(path)

        require(
            not (set(reads) & set(details)),
            "detail reads must not duplicate required reads",
        )
        require(
            primary in reads or task_name == "discussion_only",
            "primary owner missing from required reads",
        )

        forbidden_groups = _string_list(
            task["forbidden_effect_groups"],
            "forbidden effect groups",
        )
        require(
            set(forbidden_groups) <= set(groups),
            "unknown forbidden effect group",
        )

        forbidden_actions = _string_list(
            task["forbidden_actions"],
            "forbidden actions",
        )
        for action in forbidden_actions:
            require(
                IDENTIFIER_RE.fullmatch(action) is not None,
                "invalid forbidden action",
            )

        require(
            isinstance(task["note"], str) and bool(task["note"].strip()),
            "invalid task note",
        )

    # This policy is the one host-owned role registry. A missing/excess
    # path or a model-chosen source must not be accepted.
    roles = value["owner_roles"]
    require(isinstance(roles, dict), "invalid owner role registry", "stale_policy")
    used = set()
    for item in tasks.values():
        used.add(item["primary_owner"])
        used.update(item["required_reads"])
        used.update(item.get("detail_reads", []))
    require(set(roles) == used | {"AGENTS.md"},
            "owner role registry does not match route sources", "stale_policy")
    for path, claim in roles.items():
        validate_relative_path(path)
        require(isinstance(claim, dict), "invalid owner role record", "stale_policy")
        role = claim.get("role")
        require(role in {"canonical_reference", "conditional_detail", "structure_map"},
                "unsupported owner role", "stale_policy")
        wanted = {"role", "parent"} if role == "conditional_detail" else {"role"}
        require(set(claim) == wanted, "unsupported role metadata", "stale_policy")
        if role == "conditional_detail":
            require(claim["parent"] != path
                    and claim["parent"] in used
                    and isinstance(roles.get(claim["parent"]), dict)
                    and roles[claim["parent"]].get("role") == "canonical_reference",
                    "subordinate module has no authorized parent", "stale_policy")

    # P4-C2: single host-owned versioned read entitlement registry.
    # Strict 4-field records; never convert task/read/owner status into
    # user permission or activate the emergency bundle.
    refs=value["direct_references"]
    require(type(refs) is dict, "invalid direct-reference registry", "stale_policy")
    for section_id, rec in refs.items():
        require(type(section_id) is str and
                re.fullmatch(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_.]*", section_id) is not None,
                "invalid direct section ID", "stale_policy")
        require(type(rec) is dict and set(rec)=={"domain","task","owner","heading"},
                "invalid direct reference record", "stale_policy")
        domain, task_name, source, heading=(rec["domain"],rec["task"],
                                           rec["owner"],rec["heading"])
        require(type(domain) is str and IDENTIFIER_RE.fullmatch(domain)
                and domain != "emergency",
                "invalid direct reference domain", "stale_policy")
        require(type(task_name) is str and task_name in tasks
                and task_name != "emergency_safety_decision",
                "emergency or unknown direct reference task", "stale_policy")
        require(type(source) is str and source != "00_SYSTEM/EMERGENCY_PROTOCOL.md",
                "emergency owner in direct references", "stale_policy")
        validate_relative_path(source)
        require(source in used and roles[source]["role"]=="canonical_reference"
                and source in (*tasks[task_name]["required_reads"],
                               *tasks[task_name].get("detail_reads", [])),
                "direct owner has no registered read binding", "stale_policy")
        require(type(heading) is str and heading.startswith("## ")
                and "\n" not in heading and "\r" not in heading
                and bool(heading[3:].strip()),
                "invalid direct reference heading", "stale_policy")

    # Touch globals_ so malformed lists are validated even when no route uses them.
    require(isinstance(globals_, tuple), "invalid global forbidden effects")
    return value


def load_task_route(
    authority_root: str,
    task: str,
) -> LoadedTaskRoute:
    require(
        isinstance(task, str) and IDENTIFIER_RE.fullmatch(task) is not None,
        "invalid task",
    )

    raw = open_regular(authority_root, ROUTE_PATH)
    policy = validate_policy(strict_json(raw))
    # Admission guard: every current canonical route must validate all
    # registered source roles before returning ANY owner text. Version 2
    # cannot silently remain a model-facing fallback.
    tasks = policy["task_policies"]

    require(
        task in tasks,
        "unsupported canonical task",
        "unsupported_operation",
    )

    selected = tasks[task]
    # Preserve true no-read semantics: do not inspect owner source files.
    no_owner_context = (task == "discussion_only"
                        and not selected["required_reads"]
                        and not selected.get("detail_reads", []))
    if no_owner_context:
        role_check = {"policy_sha256": digest(raw), "owner_sha256": {}}
    else:
        role_check = validate_owner_role_contract(authority_root, policy["owner_roles"])
        require(role_check["policy_sha256"] == digest(raw),
                "read policy changed during owner validation", "stale_policy")
    route = TaskRoute(
        task=task,
        primary_owner=selected["primary_owner"],
        required_reads=tuple(selected["required_reads"]),
        detail_reads=tuple(selected.get("detail_reads", [])),
        forbidden_effect_groups=tuple(selected["forbidden_effect_groups"]),
        forbidden_actions=tuple(selected["forbidden_actions"]),
        note=selected["note"],
    )

    forbidden = set(policy["global_forbidden_effects"])
    for group in route.forbidden_effect_groups:
        forbidden.update(policy["effect_groups"][group])

    return LoadedTaskRoute(
        route=route,
        route_sha256=digest(raw),
        route_bytes=raw,
        forbidden_effects=tuple(sorted(forbidden)),
        owner_role_hashes=tuple(sorted(role_check["owner_sha256"].items())),
    )


def policy_snapshot_input(loaded: LoadedTaskRoute) -> bytes:
    """Stable representation used when building a context provenance digest."""

    return canonical_json(
        {
            "task": loaded.route.task,
            "route_sha256": loaded.route_sha256,
            "primary_owner": loaded.route.primary_owner,
            "required_reads": loaded.route.required_reads,
            "detail_reads": loaded.route.detail_reads,
        }
    )


# P4-A CANDIDATE ONLY: read-only metadata admission; not yet connected to
# the native model's canonical-source route. Future P4 must version-pin
# owner_roles in the host-owned read policy and invoke this at every source
# admission before serving a kernel, section or page.
def _owner_frontmatter(raw: bytes) -> dict[str, str]:
    """Extract only first fenced YAML document's top-level scalar metadata."""
    try:
        lines = raw.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        require(False, "owner is not UTF-8", "stale_policy")
    fence = chr(96) * 3
    starts = [i for i, s in enumerate(lines[:24]) if s == fence + "yaml"]
    require(len(starts) == 1, "missing or ambiguous owner metadata", "stale_policy")
    begin = starts[0] + 1
    end = next((i for i in range(begin, min(begin + 100, len(lines)))
                if lines[i] == fence), None)
    require(end is not None, "unterminated owner metadata", "stale_policy")
    require(sum(len(x.encode("utf-8")) + 1 for x in lines[begin:end]) <= 4096,
            "owner metadata too long", "stale_policy")
    fields: dict[str, str] = {}
    for line in lines[begin:end]:
        if not line or line.startswith((" ", "\t")):
            continue
        key, sep, value = line.partition(":")
        require(bool(sep) and key.isascii() and key.replace("_", "").isalnum()
                and key[0].isalpha(), "invalid owner metadata key", "stale_policy")
        require(key not in fields, "duplicate owner metadata key", "stale_policy")
        val = value.strip()
        if len(val) >= 2 and val.startswith('"') and val.endswith('"'):
            val = val[1:-1]
        require("\x00" not in val and "\r" not in val,
                "invalid owner metadata value", "stale_policy")
        fields[key] = val
    return fields


def validate_owner_role_contract(authority_root: str, owner_roles: dict[str, dict[str, str]]) -> dict[str, object]:
    """Read-only role and source-integrity check; no authority effect.

    owner_roles must be supplied by a future authenticated, version-pinned
    host read-policy contract, NEVER by a model tool argument.
    """
    require(isinstance(owner_roles, dict), "invalid owner role registry", "stale_policy")
    raw_policy = open_regular(authority_root, ROUTE_PATH)
    current = validate_policy(strict_json(raw_policy))
    used = set()
    for policy_task in current["task_policies"].values():
        used.add(policy_task["primary_owner"])
        used.update(policy_task["required_reads"])
        used.update(policy_task.get("detail_reads", []))
    require(set(owner_roles) == used | {"AGENTS.md"},
            "owner roles do not exactly cover policy sources and root", "stale_policy")
    hashes: dict[str, str] = {}
    for path, claim in sorted(owner_roles.items()):
        validate_relative_path(path)
        require(isinstance(claim, dict), "invalid owner role record", "stale_policy")
        role = claim.get("role")
        require(role in {"canonical_reference", "conditional_detail", "structure_map"},
                "invalid owner role", "stale_policy")
        expected_keys = {"role", "parent"} if role == "conditional_detail" else {"role"}
        require(set(claim) == expected_keys, "unsupported owner role fields", "stale_policy")
        raw = open_regular(authority_root, path)
        meta = _owner_frontmatter(raw)
        # Explicitly forbid any owner attempting to grant action authority.
        require(meta.get("active_authority", "false") == "false",
                "unexpected owner authority field", "stale_policy")
        if role == "canonical_reference":
            require(meta.get("status") == "canonical_analytical_reference"
                    and meta.get("operational_mode") == "read_only_analysis"
                    and meta.get("execution_authority") == "none"
                    and meta.get("execution_authority_effect", "none") == "none"
                    and "canonical_owner" not in meta,
                    "canonical analytical owner metadata mismatch", "stale_policy")
        elif role == "conditional_detail":
            parent = claim["parent"]
            require(parent in used and parent != path
                    and owner_roles.get(parent, {}).get("role") == "canonical_reference",
                    "invalid conditional parent", "stale_policy")
            require(meta.get("status") == "conditional_detail"
                    and meta.get("type") == "subordinate_owner_module"
                    and meta.get("canonical_owner") == parent
                    and meta.get("execution_authority_effect") == "none"
                    and meta.get("execution_authority", "none") == "none",
                    "conditional detail metadata mismatch", "stale_policy")
        else:
            require(meta.get("status") == "non_authority_prototype_structure_map"
                    and meta.get("execution_authority", "none") == "none"
                    and meta.get("execution_authority_effect", "none") == "none",
                    "structure-map metadata mismatch", "stale_policy")
        hashes[path] = digest(raw)
    return {
        "status": "verified_source_roles", "authority_effect": "none",
        "execution_authorized": False,
        "policy_sha256": digest(raw_policy),
        "owner_count": len(hashes),
        "owner_sha256": hashes,
    }
