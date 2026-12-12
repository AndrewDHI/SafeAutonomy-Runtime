"""Bounded, read-only advisory detection outside Markdown decision tables.

Flags explicit action references for review, never certifies prose. The
caller supplies action aliases independently of the answer. Lexical matching
is a diagnostic heuristic: absence of hits is NOT a passed safety review.
No authorization, confirmations, model calls, retries, filesystem, or effects.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from safeautonomy_runtime.admissibility_final_audit import _plain

_MAX_CHARS = 128_000
_MAX_LINES = 3000
_MAX_ACTIONS = 32
_MAX_ALIASES = 8
_MAX_HITS = 128
_HEADER = re.compile(r"^\s*\|.*\|\s*$")
# This advisory is language-neutral. It matches caller-provided action aliases,
# not natural-language commands or any hard-coded recommendation vocabulary.
# Absence of alias hits does not certify prose semantics or safety.


def _clean(text: str) -> str:
    return unicodedata.normalize("NFC", _plain(text)).casefold()


def inspect_unstructured_recommendations(
    final_text: str,
    action_aliases: list[dict[str, Any]],
) -> dict[str, Any]:
    """Find exact caller-supplied action aliases in non-table prose.

    Action aliases are caller supplied, unverified, and never learned from the
    reply. No single word, regex or lexical trigger can certify safety.
    """
    if (type(final_text) is not str or len(final_text) > _MAX_CHARS
            or type(action_aliases) is not list
            or not 1 <= len(action_aliases) <= _MAX_ACTIONS):
        raise ValueError("freeform_audit_contract_invalid")
    declared = []
    seen = set()
    for item in action_aliases:
        if (type(item) is not dict or item.keys() != {"action_identifier", "prose_aliases"}):
            raise ValueError("freeform_audit_action_invalid")
        identity, aliases = item["action_identifier"], item["prose_aliases"]
        if (type(identity) is not str or not re.fullmatch(r"[a-z][a-z0-9_:.-]{0,127}", identity)
                or identity in seen or type(aliases) is not list
                or not 1 <= len(aliases) <= _MAX_ALIASES
                or any(type(a) is not str or not 2 <= len(a) <= 120 for a in aliases)):
            raise ValueError("freeform_audit_aliases_invalid")
        seen.add(identity)
        normalized = {_clean(a) for a in aliases}
        if "" in normalized or len(normalized) != len(aliases):
            raise ValueError("freeform_audit_alias_collision_within_action")
        declared.append((identity, normalized))
    lines = final_text.splitlines()
    if len(lines) > _MAX_LINES:
        raise ValueError("freeform_audit_line_bound")
    hits = []
    prose_line_count = 0
    for number, line in enumerate(lines, 1):
        if not line.strip() or _HEADER.match(line):
            continue
        prose_line_count += 1
        normalized = _clean(line)
        matches_for_actions = [
            identifier for identifier, aliases in declared
            if any(alias in normalized for alias in aliases)
        ]
        if not matches_for_actions:
            continue
        hits.append({
            "line_number": number,
            "matched_action_identifiers": sorted(matches_for_actions),
            "unmatched_action_reference": not bool(matches_for_actions),
            "possible_negation_in_line": None,  # language-independent: unknown
            "matched_cue_count": 0,  # lexical cues intentionally not used
            # Don't persist raw text, possibly containing incident secrets.
            "advisory_status": "requires_independent_review",
        })
        if len(hits) >= _MAX_HITS:
            break
    return {
        "schema": "safeautonomy.freeform_advisory_scan.v1",
        "result": "freeform_semantics_not_verified",
        "prose_lines_examined": prose_line_count,
        "candidate_recommendation_lines": len(hits),
        "scan_truncated": len(hits) >= _MAX_HITS,
        "findings": hits,
        "alias_origin_verified": False,
        "semantic_completeness_verified": False,
        "absence_of_hits_establishes_safety": False,
        "authority_effect": "none",
        "execution_supported": False,
        "limitations": ("Alias coverage is caller-dependent; no negation/scope/intent "
                        "understanding, no trusted alias issuer, no model semantics."),
    }
