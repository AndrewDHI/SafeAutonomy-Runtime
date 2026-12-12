"""Read-only version-pinned full owner-set revision for unified NEXT_CALL.

Host-internal only. Never accepts a model-supplied owner list, action,
decision, or permission. It must be called around packet construction and
freshly at every native continuation before serving the next page.
"""
from __future__ import annotations
from typing import Any
from safeautonomy_runtime.canonical_io import (
    canonical_json,digest,open_regular,require,strict_json,
)
from safeautonomy_runtime.context_policy import (
    ROUTE_PATH,validate_policy,validate_owner_role_contract,
)

def read_registered_owner_revision(authority_root:str)->dict[str,Any]:
    raw_policy=open_regular(authority_root,ROUTE_PATH)
    policy=validate_policy(strict_json(raw_policy))
    require(policy["schema_version"]==4,
            "unified NEXT_CALL requires owner registry v4","stale_policy")
    info=validate_owner_role_contract(authority_root,policy["owner_roles"])
    expected_policy=digest(raw_policy)
    require(info["policy_sha256"]==expected_policy,
            "policy changed during role validation","stale_policy")
    hashes=info["owner_sha256"]
    require(type(hashes) is dict
            and set(hashes)==set(policy["owner_roles"])
            and len(hashes)>0,
            "incomplete registered owner revision","stale_policy")
    # Re-read policy and every owner. This closes basic mixed snapshot
    # races; the native dispatcher still must call us again at each NEXT_CALL.
    require(digest(open_regular(authority_root,ROUTE_PATH))==expected_policy,
            "policy changed after validation","stale_policy")
    for path,expected in sorted(hashes.items()):
        require(digest(open_regular(authority_root,path))==expected,
                "registered owner changed after validation","stale_policy")
    revision=digest(canonical_json({
        "contract":"safeautonomy.owner_revision.v1",
        "policy_sha256":expected_policy,
        "owners":[[path,hashes[path]] for path in sorted(hashes)],
    }))
    return {
        "status":"verified_host_owner_revision",
        "policy_sha256":expected_policy,
        "source_revision_sha256":revision,
        "registered_owner_count":len(hashes),
        "registered_owner_sha256":dict(sorted(hashes.items())),
        "canonical_sources_complete":True,
        "authority_effect":"none",
        "execution_authorized":False,
        "model_delivery_verified":False,
    }
