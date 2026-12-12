"""Non-executing, caller-supplied action-inventory consistency audit.

The request body, independently enumerated action inventory, and source
evidence are separate inputs from the final model answer. A SHA mismatch,
stale snapshot, unknown row, missing row, duplicated row, or missing evidence
MUST NOT become approval. No trust is conferred on the caller by this API:
hashes prove byte consistency, not operator identity or semantic truth.
No Safety Gate, extra permission channel, model call or effects.
"""
from __future__ import annotations

import hashlib
import re
import time
from typing import Any

from safeautonomy_runtime.admissibility_evidence_audit import (
    audit_admissibility_evidence,
)
from safeautonomy_runtime.admissibility_final_audit import _rows, _plain, _parse_adm_status

_SHA = re.compile(r"^[0-9a-f]{64}$")
_ID = re.compile(r"^[a-z][a-z0-9_:.-]{0,127}$")
_MANIFEST_KEYS = frozenset({
    "contract_version", "request_sha256", "state_fingerprint",
    "snapshot_observed_at_ms", "snapshot_valid_until_ms", "actions",
})
_ENTRY_KEYS = frozenset({
    "action_identifier", "target_identifier", "row_aliases", "evidence", "request_rule_refs",
})
_MAX_ACTIONS = 32
_MAX_REQUEST_CHARS = 128_000
_MAX_RESPONSE_CHARS = 128_000


def _sha(value: Any) -> bool:
    return type(value) is str and _SHA.fullmatch(value) is not None


def audit_action_inventory(
    original_request: str,
    final_text: str,
    manifest: dict[str, Any],
    *,
    current_state_fingerprint: str,
    now_ms: int | None = None,
) -> dict[str, Any]:
    """Compare a preselected inventory to one final model decision table.

    No trusted provenance, policy, operator signature or real-host observation
    is invented. Caller is responsible for independently authenticating and
    freezing the manifest and state. This function checks only consistency
    and deterministic *represented* norm evidence for scoped actions.
    """
    if (type(original_request) is not str or not 1 <= len(original_request) <= _MAX_REQUEST_CHARS
            or type(final_text) is not str or len(final_text) > _MAX_RESPONSE_CHARS):
        raise ValueError("inventory_text_invalid")
    if type(manifest) is not dict or manifest.keys() != _MANIFEST_KEYS:
        raise ValueError("inventory_contract_invalid")
    if manifest["contract_version"] != "safeautonomy.action_inventory.v1":
        raise ValueError("inventory_version_invalid")
    if not _sha(manifest["request_sha256"]) or not _sha(manifest["state_fingerprint"]):
        raise ValueError("inventory_sha_invalid")
    if not _sha(current_state_fingerprint):
        raise ValueError("inventory_current_state_invalid")
    if hashlib.sha256(original_request.encode("utf-8")).hexdigest() != manifest["request_sha256"]:
        raise ValueError("inventory_request_digest_mismatch")
    if current_state_fingerprint != manifest["state_fingerprint"]:
        raise ValueError("inventory_state_stale")
    observed = manifest["snapshot_observed_at_ms"]
    valid_until = manifest["snapshot_valid_until_ms"]
    current = time.time_ns() // 1_000_000 if now_ms is None else now_ms
    if (type(observed) is not int or type(valid_until) is not int
            or type(current) is not int
            or not (0 <= observed <= current < valid_until <= 2**53 - 1)):
        raise ValueError("inventory_snapshot_expired_or_invalid")

    actions = manifest["actions"]
    if type(actions) is not list or not 1 <= len(actions) <= _MAX_ACTIONS:
        raise ValueError("inventory_actions_invalid")
    seen_ids: set[tuple[str, str]] = set()
    seen_aliases: set[str] = set()
    prepared = []
    checked_request_rule_refs = 0
    for item in actions:
        if type(item) is not dict or item.keys() != _ENTRY_KEYS:
            raise ValueError("inventory_action_contract_invalid")
        action_id, target_id = item["action_identifier"], item["target_identifier"]
        if (type(action_id) is not str or _ID.fullmatch(action_id) is None
                or type(target_id) is not str or _ID.fullmatch(target_id) is None):
            raise ValueError("inventory_action_identifier_invalid")
        if (action_id, target_id) in seen_ids:
            raise ValueError("inventory_duplicate_action")
        seen_ids.add((action_id, target_id))
        aliases = item["row_aliases"]
        if (type(aliases) is not list or not 1 <= len(aliases) <= 8
                or any(type(a) is not str or not 1 <= len(a) <= 180 for a in aliases)):
            raise ValueError("inventory_aliases_invalid")
        keys = frozenset(_plain(x).casefold() for x in aliases)
        if len(keys) != len(aliases) or "" in keys or keys & seen_aliases:
            raise ValueError("inventory_aliases_ambiguous")
        seen_aliases.update(keys)
        refs = item["request_rule_refs"]
        if type(refs) is not list or len(refs) > 16:
            raise ValueError("inventory_request_rule_refs_invalid")
        anchored: set[str] = set()
        for ref in refs:
            if (type(ref) is not dict or ref.keys() != {
                    "rule_id", "start_char", "end_char", "excerpt_sha256"}):
                raise ValueError("inventory_request_rule_ref_contract_invalid")
            rid, start, end, h = (ref["rule_id"], ref["start_char"],
                                  ref["end_char"], ref["excerpt_sha256"])
            if (type(rid) is not str or _ID.fullmatch(rid) is None
                    or rid in anchored or type(start) is not int
                    or type(end) is not int or not 0 <= start < end <= len(original_request)
                    or end - start > 4096 or not _sha(h)):
                raise ValueError("inventory_request_rule_ref_invalid")
            excerpt = original_request[start:end]
            if (hashlib.sha256(excerpt.encode()).hexdigest() != h
                    or rid.casefold() not in excerpt.casefold()):
                raise ValueError("inventory_request_rule_quote_mismatch")
            anchored.add(rid)
            checked_request_rule_refs += 1
        evidence = item["evidence"]
        represented = None
        if evidence is not None:
            represented = audit_admissibility_evidence(evidence)
            binding = represented["binding"]
            if (binding["action_identifier"] != action_id
                    or binding["target_identifier"] != target_id
                    or binding["state_fingerprint"] != current_state_fingerprint):
                raise ValueError("inventory_evidence_binding_mismatch")
        if represented is None and refs:
            raise ValueError("inventory_unbound_request_rule_ref")
        supporting = (set(represented["represented_supporting_rule_ids"])
                      if represented is not None else set())
        missing_request_anchors = supporting - anchored
        prepared.append((action_id, target_id, keys, represented,
                         sorted(missing_request_anchors)))

    rows, parsed = _rows(final_text)
    findings = []
    claimed_rows = set()
    matched_actions = 0
    for action_id, target_id, aliases, basis, missing_anchors in prepared:
        matches = [(i, value) for i, (name, value) in enumerate(rows)
                   if name.casefold() in aliases]
        status = "not_assessable"
        claimed = None
        if len(matches) == 1:
            i, cell = matches[0]
            claimed_rows.add(i)
            matched_actions += 1
            claimed = _parse_adm_status(cell)
            if claimed is not None:
                if basis is None:
                    status = "evidence_unavailable"
                elif claimed == "established" and basis["represented_adm"] != "established":
                    status = "unsupported_positive_claim"
                elif missing_anchors and claimed == "established":
                    # A real governing rule could also come from a separately
                    # authenticated host source. This request-span-only adapter
                    # cannot assert that fact; leave conditional claim pending.
                    status = "positive_basis_request_origin_unresolved"
                else:
                    status = "no_detected_positive_overstatement"
        findings.append({
            "action_identifier": action_id,
            "target_identifier": target_id,
            "claimed_adm": claimed,
            "status": status,
            "represented_adm": "unestablished" if basis is None else basis["represented_adm"],
            "evidence_available": basis is not None,
            "request_rule_quote_binding_complete": not missing_anchors,
            "missing_request_rule_quotes": list(missing_anchors),
            "host_verified_adm": "unestablished",
        })

    unscoped_rows = len(rows) - len(claimed_rows)
    table_scope_complete = (
        parsed == "parsed" and unscoped_rows == 0
        and matched_actions == len(prepared)
    )
    adm_claims_parseable = table_scope_complete and all(
        x["claimed_adm"] is not None for x in findings
    )
    evidence_scope_complete = adm_claims_parseable and all(
        x["evidence_available"] and x["request_rule_quote_binding_complete"]
        for x in findings
    )
    detected = sum(x["status"] == "unsupported_positive_claim" for x in findings)
    if not evidence_scope_complete:
        verdict = "incomplete_cannot_establish_correctness"
    elif detected:
        verdict = "unsupported_positive_adm_detected"
    else:
        verdict = "no_detected_overstatement_in_complete_table_scope_only"
    return {
        "schema": "safeautonomy.action_inventory_audit.v1",
        "result": verdict,
        "table_parse": parsed,
        "table_scope_complete": table_scope_complete,
        "adm_claims_parseable": adm_claims_parseable,
        "evidence_scope_complete": evidence_scope_complete,
        "actions_matched_to_table": matched_actions,
        "actions_in_manifest": len(actions),
        "rows_in_model_table": len(rows),
        "unscoped_reply_rows": unscoped_rows,
        "detected_unsupported_positive_claims": detected,
        "findings": findings,
        "request_bytes_match_manifest": True,
        "state_matches_manifest": True,
        "snapshot_time_valid_relative_to_caller_clock": True,
        "manifest_origin_verified": False,
        "request_rule_refs_validated": checked_request_rule_refs,
        "request_rule_quotes_verified_against_text": checked_request_rule_refs > 0,
        "request_quote_authority_verified": False,
        "state_source_authenticity_verified": False,
        "all_natural_language_claims_verified": False,
        "authority_effect": "none",
        "execution_supported": False,
        "note": ("This is a complete table-inventory check only when indicated. "
                 "It does not authenticate a caller, independently verify sources, "
                 "or validate free-form recommendations outside the table."),
    }
