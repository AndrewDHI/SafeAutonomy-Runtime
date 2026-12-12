"""P4-C4 isolated Python dispatcher: one read-only canonical source contract.

Trusted caller: native host AFTER its own admission and tool-call validation.
This module NEVER infers operator intent or approval and cannot execute work.
"""
from __future__ import annotations
from typing import Any
from safeautonomy_runtime.canonical_io import digest, open_regular, require
from safeautonomy_runtime.route_contract import resolve_route, CANONICAL_BOOTSTRAP_SECTIONS
from safeautonomy_runtime.context_plane import deliver_kernel
from safeautonomy_runtime.p4c2_metadata_and_full_owners import resolve_prepared
from safeautonomy_runtime.p4c2_direct_references import resolve_direct_reference
from safeautonomy_runtime.p4c3_owner_revision import read_registered_owner_revision

NO_EFFECT: dict[str, Any] = {
    "authority_effect":"none", "execution_authorized":False,
    "changed":"nothing", "model_delivery_verified":False,
    "canonical_delivery_complete":False,
    "original_action_coverage_verified":False,
}
ACTIVATION_FIELDS=("evidence_source","hazard_evidence","material_consequence")
BASE_MODES=frozenset(("plan","task_context","section","index","emergency","continue","capability"))

def _request(value:object)->dict[str,Any]:
    require(type(value) is dict,"invalid unified request","scope_violation")
    req:dict[str,Any]=value
    mode=req.get("mode")
    require(type(mode) is str and mode in BASE_MODES,
            "unsupported unified route mode","scope_violation")
    expected={
        "plan":{"mode","task"},
        "task_context":{"mode","task"},
        "section":{"mode","section_id"},
        "index":{"mode","domain"},
        "emergency":{"mode","activation"},
        "continue":{"mode","cursor"},
        "capability":{"mode","capability"},
    }[mode]
    require(set(req)==expected,"mixed, extra or missing arguments","scope_violation")
    if mode=="emergency":
        activation=req["activation"]
        require(type(activation) is dict and set(activation)==set(ACTIVATION_FIELDS),
                "invalid represented emergency activation","scope_violation")
        for k in ACTIVATION_FIELDS:
            v=activation[k]
            low=4 if k=="evidence_source" else 16
            high=400 if k=="evidence_source" else 1000
            require(type(v) is str and low<=len(v)<=high and bool(v.strip()),
                    "invalid represented hazard field","scope_violation")
    elif mode in ("plan","task_context"):
        require(type(req["task"]) is str and bool(req["task"]),
                "missing exact task","scope_violation")
    elif mode=="section":
        require(type(req["section_id"]) is str and bool(req["section_id"]),
                "invalid exact section","scope_violation")
    elif mode=="index":
        require(type(req["domain"]) is str and bool(req["domain"]),
                "invalid exact domain","scope_violation")
    elif mode=="continue":
        require(type(req["cursor"]) is str and bool(req["cursor"]),
                "invalid host cursor","scope_violation")
    return req

def _revision(root:str)->dict[str,Any]:
    result=read_registered_owner_revision(root)
    require(result["canonical_sources_complete"] is True and
            result["execution_authorized"] is False,
            "registered source revision unavailable","stale_policy")
    return result

def _finish(root:str,before:dict[str,Any],data:dict[str,Any])->dict[str,Any]:
    after=_revision(root)
    require(before["source_revision_sha256"]==after["source_revision_sha256"]
            and before["policy_sha256"]==after["policy_sha256"],
            "registered source changed during delivery preparation","stale_policy")
    require(data["status"]=="ok","missing canonical source","stale_policy")
    return {
        **data,
        "registered_owner_count":after["registered_owner_count"],
        "registered_owner_revision_sha256":after["source_revision_sha256"],
        "route_policy_sha256":after["policy_sha256"],
        "transport_status":"full_internal_source_prepared_native_delivery_unverified",
        **NO_EFFECT,
    }

def resolve_unified(
    authority_root:str,
    request:object,
    *,
    host_admitted_section_id:str|None=None,
    host_admitted_domain:str|None=None,
)->dict[str,Any]:
    """Prepare source only; host-only admission fields are never model args.

    Native host must handle continue (original selector + fresh source packet)
    and capability (actual installed/enabled tool catalog). No Python fallback.
    """
    req=_request(request)
    mode=req["mode"]
    if mode in ("continue","capability"):
        require(False,"mode belongs to authenticated native host","scope_violation")
    if mode in ("plan","task_context"):
        require(host_admitted_domain is None and host_admitted_section_id is None,
                "unexpected direct admission for task mode","scope_violation")
        if mode=="plan":
            return {**resolve_prepared(authority_root,req),**NO_EFFECT}
        before=_revision(authority_root)
        data=resolve_prepared(authority_root,req)
        return _finish(authority_root,before,data)
    if mode in ("section","index"):
        if mode=="index":
            return {**resolve_direct_reference(
                        authority_root,req,
                        host_admitted_domain=host_admitted_domain,
                        host_admitted_section_id=host_admitted_section_id),
                    **NO_EFFECT}
        before=_revision(authority_root)
        data=resolve_direct_reference(
            authority_root,req,
            host_admitted_section_id=host_admitted_section_id,
            host_admitted_domain=host_admitted_domain)
        return _finish(authority_root,before,data)

    require(mode=="emergency" and host_admitted_section_id is None
            and host_admitted_domain is None,
            "invalid emergency host admission","scope_violation")
    before=_revision(authority_root)
    emergency=resolve_route(authority_root,{"kind":"bootstrap","route":"emergency"})
    require(emergency["status"]=="ok" and emergency["kind"]=="bootstrap" and
            emergency["content_status"]=="verified_canonical_sections",
            "emergency route unavailable","stale_policy")
    sections=emergency["result"]["sections"]
    expected=[x for x in CANONICAL_BOOTSTRAP_SECTIONS if x[0]=="emergency_safety_decision"]
    require(type(sections) is list and len(sections)==len(expected)==10,
            "all ten emergency source sections required","stale_policy")
    for item,(task,detail,path,heading) in zip(sections,expected):
        require(item["task"]==task and item["detail"]==detail
                and item["path"]==path and item["heading"]==heading
                and item["complete"] is True and item["delivered"] is True
                and type(item["text"]) is str
                and item["delivered_bytes"]==len(item["text"].encode("utf-8"))
                and item["detail_sha256"]==digest(item["text"].encode("utf-8"))
                and item["owner_sha256"]==digest(open_regular(authority_root,path)),
                "incomplete or changed Emergency source","stale_policy")
    kroute=deliver_kernel(authority_root,task="emergency_safety_decision")
    kernel=kroute["kernel"]
    require(kroute["delivery"]=="primary_owner_kernel"
            and kernel["complete"] is True and kernel["delivered"] is True
            and type(kernel["text"]) is str
            and kernel["delivered_bytes"]==len(kernel["text"].encode("utf-8"))
            and kroute["owner_sha256"]==
                digest(open_regular(authority_root,kroute["primary_owner"])),
            "primary emergency kernel unverified","stale_policy")
    data={
        "status":"ok","mode":"emergency",
        "source_granularity":"c5_ten_sections_plus_primary_kernel",
        "selection_basis":"host_fixed_emergency_c5",
        "emergency_route":"read_only_assessment",
        "represented_activation_fields":{
            key:"caller_represented_unverified" for key in ACTIVATION_FIELDS
        },
        "trigger_verified_by_host":False,
        "emergency_assessment_only":True,
        "canonical_sections_verified":10,
        "sections":sections,
        "primary_owner":kroute["primary_owner"],
        "primary_kernel":kernel,
        "primary_kernel_complete":True,
        "all_ten_sections_source_read_complete":True,
        "source_read_complete":True,
        **NO_EFFECT,
    }
    return _finish(authority_root,before,data)
