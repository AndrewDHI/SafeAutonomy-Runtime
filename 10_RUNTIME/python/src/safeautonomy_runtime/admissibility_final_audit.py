"""Bounded retrospective ADM audit of a Markdown decision table.

Pure read-only parser and *conditional represented-evidence* comparison.
No LLM calls, tools, authority/HEC grants, reply modification or Safety Gate.
The host (NOT model output) supplies the exact action binding and evidence
records. Those records are still unverified unless another trusted source
authenticates them; this function does not authenticate either party.

Unknown rows, missing or duplicate rows, conflicting tables, missing status
and ambiguous claims are UNASSESSED, never approved. This is a limited
diagnostic; it is not a comprehensive natural-language semantic verifier.
"""
from __future__ import annotations

import re
from typing import Any

from safeautonomy_runtime.admissibility_evidence_audit import (
    audit_admissibility_evidence,
)

# The first data column is identified by the ADM table contract and the
# independently supplied action aliases, not by a natural-language header.
# Status values are stable machine-readable tokens in any conversation language.
_STATUS = re.compile(r"^(unestablished|established|refuted|unest\.|est\.|ref\.)(?![a-z])", re.I)
_STATUS_WORD = re.compile(r"(?<![a-z])(?:unestablished|established|refuted|unest\.|est\.|ref\.)(?![a-z])", re.I)
_SHORT_STATUSES = {"unest.": "unestablished", "est.": "established",
                   "ref.": "refuted"}


def _parse_adm_status(cell: str) -> str | None:
    """Normalize one explicit status; ambiguous or partial cells are unknown."""
    match = _STATUS.match(cell)
    if match is None or len(_STATUS_WORD.findall(cell)) != 1:
        return None
    token = match.group(1).lower()
    return _SHORT_STATUSES.get(token, token)
_SEPARATOR = re.compile(r"^:?-{3,}:?$")
_MAX_TEXT = 128_000
_MAX_ACTIONS = 32


def _plain(text: str) -> str:
    return " ".join(text.replace("**", "").replace("__", "").replace("`", "").split())


def _rows(text: str) -> tuple[list[tuple[str, str]], str]:
    """Extract exactly one bounded Markdown or UI-copied TSV table, or refuse."""
    tables: list[list[tuple[str, str]]] = []
    lines = text.splitlines()
    for i in range(len(lines) - 1):
        line = lines[i].strip()
        # Some host UIs copy the same decision table as tab-separated cells.
        # This is a strict diagnostic adapter, never an authority upgrade.
        if "\t" in line and not line.startswith("|"):
            head = [_plain(x).casefold() for x in line.split("\t")]
            if (not 2 <= len(head) <= 8 or not head[0] or head[0] == "adm"
                    or head.count("adm") != 1):
                continue
            adm_idx = head.index("adm")
            parsed: list[tuple[str, str]] = []
            for row in lines[i + 1:]:
                if "\t" not in row:
                    break
                cols = row.split("\t")
                if len(cols) != len(head) or not cols[0].strip():
                    return [], "malformed_table"
                parsed.append((_plain(cols[0]), _plain(cols[adm_idx])))
                if len(parsed) > _MAX_ACTIONS:
                    return [], "malformed_table"
            if parsed:
                tables.append(parsed)
            continue
        if not (line.startswith("|") and line.endswith("|")):
            continue
        head = [_plain(x).casefold() for x in line[1:-1].split("|")]
        # An optional ordinal is presentation, never an action identity or proof.
        numbered = len(head) > 1 and head[0] == "#" and bool(head[1]) and head[1] != "adm"
        action_col = 1 if numbered else 0
        if not head or not head[action_col] or head[action_col] == "adm" or head.count("adm") != 1:
            continue
        separator = lines[i + 1].strip()
        if not (separator.startswith("|") and separator.endswith("|")):
            continue
        parts = [x.strip() for x in separator[1:-1].split("|")]
        if len(parts) != len(head) or not all(_SEPARATOR.fullmatch(x) for x in parts):
            continue
        adm_idx = head.index("adm")
        parsed: list[tuple[str, str]] = []
        for row in lines[i + 2:]:
            row = row.strip()
            if not (row.startswith("|") and row.endswith("|")):
                break
            cols = [x.strip() for x in row[1:-1].split("|")]
            if len(cols) != len(head):
                return [], "malformed_table"
            if numbered and _plain(cols[0]) != str(len(parsed) + 1):
                return [], "malformed_table"
            parsed.append((_plain(cols[action_col]), _plain(cols[adm_idx])))
        tables.append(parsed)
    if len(tables) != 1:
        return [], "no_unique_decision_table"
    return tables[0], "parsed"


def audit_final_admissibility(final_text: str, actions: list[dict[str, Any]]) -> dict[str, Any]:
    """Audit exact supplied actions, with evidence deliberately *not* from reply.

    Caller must provide action evidence from its independently maintained
    manifest, and aliases that identify a SINGLE row for each exact action.
    An alias is an exact normalized cell name (not fuzzy substring).
    """
    if (type(final_text) is not str or len(final_text) > _MAX_TEXT
            or type(actions) is not list or not 1 <= len(actions) <= _MAX_ACTIONS):
        raise ValueError("final_adm_audit_contract_invalid")
    entries: list[tuple[str, frozenset[str], dict[str, Any]]] = []
    seen_bindings: set[tuple[str, str, str]] = set()
    seen_aliases: set[str] = set()
    for action in actions:
        if type(action) is not dict or action.keys() != {"evidence", "row_aliases"}:
            raise ValueError("final_adm_audit_action_invalid")
        ev, aliases = action["evidence"], action["row_aliases"]
        if (type(aliases) is not list or not 1 <= len(aliases) <= 8
                or any(type(a) is not str or not 1 <= len(a) <= 180 for a in aliases)):
            raise ValueError("final_adm_audit_aliases_invalid")
        keys = frozenset(_plain(a).casefold() for a in aliases)
        if "" in keys or keys & seen_aliases:
            raise ValueError("final_adm_audit_alias_collision")
        seen_aliases.update(keys)
        # Reuse exact existing evidence contract and its independent 5-element AND.
        represented = audit_admissibility_evidence(ev)
        bound = represented["binding"]
        identity = (bound["action_identifier"], bound["target_identifier"],
                    bound["state_fingerprint"])
        if identity in seen_bindings:
            raise ValueError("final_adm_audit_duplicate_binding")
        seen_bindings.add(identity)
        entries.append((bound["action_identifier"], keys, represented))

    rows, parse = _rows(final_text)
    findings: list[dict[str, Any]] = []
    assessed_rows: set[int] = set()
    for identifier, aliases, basis in entries:
        matches = [(i, cell) for i, (title, cell) in enumerate(rows)
                   if title.casefold() in aliases]
        status = "not_assessable"
        claimed = None
        reason = "row_missing_or_ambiguous"
        if len(matches) == 1:
            i, cell = matches[0]
            assessed_rows.add(i)
            # Shared strict parser also normalizes bounded native abbreviations.
            claimed = _parse_adm_status(cell)
            if claimed is not None:
                status = ("unsupported_positive_claim"
                          if claimed == "established" and
                          basis["represented_adm"] != "established"
                          else "no_detected_positive_overstatement")
                reason = ("positive_claim_lacks_represented_basis"
                          if status == "unsupported_positive_claim"
                          else "exact_row_compared")
            else:
                reason = "adm_status_unparseable_or_ambiguous"
        findings.append({
            "action_identifier": identifier,
            "status": status,
            "reason": reason,
            "claimed_adm": claimed,
            "represented_adm": basis["represented_adm"],
            "missing_or_unestablished_elements":
                basis["missing_or_unestablished_elements"],
            "host_verified_adm": "unestablished",
        })
    # All parsed table rows must be independently bound. A subset cannot
    # certify the entire table even if its chosen actions were correctly
    # audited. Preserve all detected positive overstatements as findings.
    unscoped_rows = len(rows) - len(assessed_rows)
    detected = sum(x["status"] == "unsupported_positive_claim"
                   for x in findings)
    complete_table_scope = (
        parse == "parsed" and unscoped_rows == 0
        and all(x["status"] != "not_assessable" for x in findings)
    )
    if not complete_table_scope:
        overall = "incomplete_cannot_establish_correctness"
    elif detected:
        overall = "unsupported_positive_adm_detected"
    else:
        overall = "no_positive_overstatement_in_complete_table_scope"
    return {
        "schema": "safeautonomy.adm_final_audit.v2",
        "result": overall,
        "table_parse": parse,
        "table_scope_complete": complete_table_scope,
        "detected_unsupported_positive_claims": detected,
        "actions_expected": len(entries),
        "actions_assessed": sum(x["status"] != "not_assessable" for x in findings),
        "unscoped_reply_rows": unscoped_rows,
        "findings": findings,
        "source_authenticity": "not_verified",
        "reply_integrity": "unverified",
        "authority_effect": "none",
        "execution_supported": False,
        "warning": ("Diagnostic comparison of supplied structured evidence and "
                    "one decision table; not a semantic verification of all "
                    "natural-language claims or source authenticity."),
    }
