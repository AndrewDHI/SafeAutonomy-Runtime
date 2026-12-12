"""Read-only source-byte integrity for SafeAutonomy's existing 00_SYSTEM tree.

This is NOT a source identity verifier. The process supplying authority_root
and expected_sha256 may itself be untrusted; digest matches don't establish
owner approval, semantic truth, scope permission, or ADM. No registry or
new owner policy is created and no mutation or execution path is provided.
"""
from __future__ import annotations

import re
from typing import Any

from safeautonomy_runtime.canonical_io import (
    ContextDenied, digest, open_regular, require, validate_relative_path,
)

_SHA = re.compile(r"^[0-9a-f]{64}$")
_OWNER_ROOT = "00_SYSTEM/"


def compare_owner_source_bytes(
    authority_root: str, source_path: str, expected_sha256: str,
) -> dict[str, Any]:
    """Compare an existing bounded canonical owner file with a supplied pin.

    The caller must obtain authority_root and *trusted* expected pin via
    separate host code, not via model-authored tool arguments. This function
    does NOT test if that obligation was met; never use a match as a grant.
    """
    require(type(authority_root) is str, "source_root_contract_invalid")
    require(type(source_path) is str, "source_path_contract_invalid")
    validate_relative_path(source_path)
    require(
        source_path.startswith(_OWNER_ROOT)
        and source_path.count("/") == 1
        and source_path.lower().endswith(".md"),
        "source_path_outside_canonical_owner",
        "scope_violation",
    )
    require(type(expected_sha256) is str and _SHA.fullmatch(expected_sha256),
            "source_expected_digest_invalid")
    try:
        raw = open_regular(authority_root, source_path)
    except ContextDenied:
        raise
    except OSError as exc:
        raise ContextDenied("source_read_failed") from exc
    current = digest(raw)
    return {
        "schema": "safeautonomy.source_integrity_check.v1",
        "source_path": source_path,
        "current_sha256": current,
        "digest_matches_supplied_pin": current == expected_sha256,
        "source_integrity": ("matches_supplied_digest"
                             if current == expected_sha256 else "digest_mismatch"),
        "configured_root_identity_verified": False,
        "expected_pin_origin_verified": False,
        "operator_approval_verified": False,
        "semantic_truth_verified": False,
        "source_admissibility_verified": False,
        "authority_effect": "none",
        "execution_supported": False,
        "changed": "nothing",
    }
