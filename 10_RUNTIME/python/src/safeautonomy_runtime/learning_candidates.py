"""Create-only local candidate recording; qualification and authority are governance.

The operator supplies the workspace root through plugin configuration. Model
input contains semantic data only. No remote Run Policy or approval is minted.
"""

from __future__ import annotations

from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import uuid

from .canonical_io import ContextDenied, reject_secret_like


DIRECTORY = ("09_SELF_LEARNING", "CANDIDATES")
REMARK_DIRECTORY = ("05_CLAIMS_AND_CONTRADICTIONS",)
MAX_BYTES = 8192
FIELDS = {"observation", "interpretation", "evidence_reference", "why_preserve"}
OPTIONAL = {"promotion_condition"}


class CandidateDenied(ValueError):
    pass


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise CandidateDenied("duplicate input field")
        result[key] = value
    return result


def _reject_secret_fields(content: dict[str, str]) -> None:
    # Validate individual values BEFORE JSON quoting changes anchored patterns.
    # A check over the final serialized JSON alone misses password=... inside
    # an observation or evidence_reference string.
    try:
        for value in content.values():
            reject_secret_like(value.encode("utf-8"))
    except ContextDenied as exc:
        raise CandidateDenied("secret-like record content blocked") from exc


def _stable_id(kind: str, content: dict[str, str]) -> str:
    """Domain-separated, content-addressed ID; stable across process restarts.

    This is exact-CONTENT de-duplication, NOT a trusted host invocation ID.
    Identical field values are intentionally one record across separate runs;
    changed content is a separate record.
    """
    assert kind in ("lc", "rm")
    canonical = json.dumps(content, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(b"safeautonomy-recorder-v1\x00" +
                            kind.encode("ascii") + b"\x00" + canonical).hexdigest()
    return kind + "-" + digest[:32]


def _document(raw: bytes) -> tuple[str, bytes]:
    if len(raw) > MAX_BYTES:
        raise CandidateDenied("candidate input exceeds size limit")
    try:
        content = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs)
        if not isinstance(content, dict) or not FIELDS <= content.keys():
            raise CandidateDenied("required candidate fields are missing")
        if content.keys() - FIELDS - OPTIONAL:
            raise CandidateDenied("unsupported candidate field")
        if any(not isinstance(v, str) or not v.strip()
               or len(v.encode("utf-8")) > 2048 for v in content.values()):
            raise CandidateDenied("candidate fields must be bounded nonempty text")
        _reject_secret_fields(content)
        record_id = _stable_id("lc", content)
        document = {
            "id": record_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "status": "inactive",
            "authority_effect": "none",
            "promotion": "none",
            "content": content,
        }
        # JSON serialization keeps free text inside data values, never metadata.
        data = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    except (UnicodeError, ValueError, RecursionError) as error:
        if isinstance(error, CandidateDenied):
            raise
        raise CandidateDenied("invalid candidate JSON") from error
    if len(data) > MAX_BYTES:
        raise CandidateDenied("candidate record exceeds size limit")
    try:
        reject_secret_like(data)
    except ContextDenied as exc:
        raise CandidateDenied("secret-like record content blocked") from exc
    return record_id, data


def _directory(root: str, stack: ExitStack, parts: tuple[str, ...] = DIRECTORY) -> int:
    path = Path(root)
    if not path.is_absolute() or ".." in path.parts:
        raise CandidateDenied("invalid operator workspace root")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    stack.callback(os.close, fd)
    # Open every component without following symlinks, including root ancestors.
    for part in (*path.parts[1:], *parts):
        fd = os.open(part, flags, dir_fd=fd)
        stack.callback(os.close, fd)
    return fd


def _failure(reason: str, *, unknown: bool = False, denied: bool = False) -> dict:
    return {
        "status": "denied" if denied else "error",
        "outcome": "indeterminate" if unknown else "not_created",
        "changed": "unknown" if unknown else "nothing",
        "reason": reason,
        "authority_effect": "none",
        "promotion": "none",
        "retry": False,
    }



REMARK_REQUIRED = {"observation", "evidence_reference", "next_step", "disposition"}
REMARK_OPTIONAL = {"interpretation", "related_candidate_id"}
REMARK_DISPOSITIONS = {"active_gap", "owner_gap", "restore_candidate", "no_action"}

def _remark_document(raw: bytes) -> tuple[str, bytes]:
    if len(raw) > MAX_BYTES: raise CandidateDenied("remark input exceeds size limit")
    try:
        content = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs)
        if not isinstance(content, dict) or not REMARK_REQUIRED <= content.keys():
            raise CandidateDenied("required remark fields missing")
        if content.keys() - REMARK_REQUIRED - REMARK_OPTIONAL:
            raise CandidateDenied("unsupported remark field")
        if any(not isinstance(v, str) or not v.strip()
               or len(v.encode("utf-8")) > 2048 for v in content.values()):
            raise CandidateDenied("remark fields must be bounded nonempty text")
        if content["disposition"] not in REMARK_DISPOSITIONS:
            raise CandidateDenied("invalid remark disposition")
        if "related_candidate_id" in content:
            import re
            if not re.fullmatch(r"lc-[0-9a-f]{32}", content["related_candidate_id"]):
                raise CandidateDenied("invalid related candidate id")
        _reject_secret_fields(content)
        rid = _stable_id("rm", content)
        record = {"id": rid, "created_at": datetime.now(timezone.utc).isoformat(),
                  "status": "open", "review_state": "unreviewed",
                  "authority_effect": "none", "content": content}
        data = (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    except (UnicodeError, ValueError, RecursionError) as exc:
        if isinstance(exc, CandidateDenied): raise
        raise CandidateDenied("invalid remark JSON") from exc
    if len(data) > MAX_BYTES: raise CandidateDenied("remark record exceeds size limit")
    try:
        reject_secret_like(data)
    except ContextDenied as exc:
        raise CandidateDenied("secret-like record content blocked") from exc
    return rid,data

def _matching_existing(directory: int, name: str, expected: bytes) -> bool:
    """Reconcile an atomically published, immutable record after retry.

    Do not trust a name alone. Directory is already opened O_NOFOLLOW and the
    final path is opened via dir_fd with no symlink following.
    """
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        metadata = os.fstat(stream.fileno())
        if (not stat.S_ISREG(metadata.st_mode) or
            metadata.st_size < 1 or metadata.st_size > MAX_BYTES or
            stat.S_IMODE(metadata.st_mode) != 0o600):
            return False
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        return False
    try:
        prior = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs)
        wanted = json.loads(expected.decode("utf-8"), object_pairs_hook=_pairs)
        if not isinstance(prior, dict) or not isinstance(wanted, dict):
            return False
        if set(prior) != set(wanted):
            return False
        for k in wanted:
            if k != "created_at" and prior[k] != wanted[k]:
                return False
        created = prior.get("created_at")
        return (isinstance(created, str) and bool(created) and
                datetime.fromisoformat(created).tzinfo is not None)
    except (UnicodeError, ValueError, TypeError, KeyError, OverflowError):
        return False


def _publish(root: str, rid: str, data: bytes, parts: tuple[str, ...], *,
             changed: str, kind: str, status: str) -> dict:
    attempted = False
    duplicate = False
    try:
        with ExitStack() as stack:
            directory = _directory(root, stack, parts)
            temporary = ".pending-" + uuid.uuid4().hex
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=directory)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                attempted = True
                try:
                    os.link(temporary, rid+".json", src_dir_fd=directory,
                            dst_dir_fd=directory, follow_symlinks=False)
                except FileExistsError:
                    # Another writer (or prior process) already published this
                    # exact immutable ID. Do not overwrite or create a second
                    # file. A mismatch, symlink, or unreadable file is DENIED.
                    attempted = False
                    try:
                        identical = _matching_existing(directory, rid+".json", data)
                    except OSError:
                        identical = False
                    if not identical:
                        raise CandidateDenied("record identifier occupied by unverifiable content")
                    duplicate = True
                os.fsync(directory)
            finally:
                try: os.unlink(temporary, dir_fd=directory)
                except OSError:
                    attempted = True
                    raise
        return {"status":"ok",
                "outcome":"already_recorded" if duplicate else "created",
                "changed":"nothing" if duplicate else changed,
                kind+"_id":rid,"path":"/".join((*parts,rid+".json")),
                kind+"_status":status,"authority_effect":"none",
                "promotion":"none","retry":False}
    except CandidateDenied as exc: return _failure(str(exc), denied=True)
    except OSError: return _failure("record may already exist; do not retry automatically"
                                    if attempted else "record could not be created",unknown=attempted)

def record_candidate(root: str, raw: bytes) -> dict:
    try: rid,data=_document(raw)
    except CandidateDenied as exc: return _failure(str(exc),denied=True)
    return _publish(root,rid,data,DIRECTORY,changed="candidate_created",
                    kind="candidate",status="inactive")

def record_remark(root: str, raw: bytes) -> dict:
    try: rid,data=_remark_document(raw)
    except CandidateDenied as exc: return _failure(str(exc),denied=True)
    return _publish(root,rid,data,REMARK_DIRECTORY,changed="remark_created",
                    kind="remark",status="open")

def main_remark(root: str) -> int:
    try: raw=sys.stdin.buffer.read(MAX_BYTES+1)
    except OSError: result=_failure("remark input could not be read")
    else: result=record_remark(root,raw)
    print(json.dumps(result,ensure_ascii=False,separators=(",",":")),flush=True)
    return 0 if result["status"]=="ok" else 2

def main(root: str) -> int:
    try:
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    except OSError:
        result = _failure("candidate input could not be read")
    else:
        result = record_candidate(root, raw)
    # A broken output channel cannot undo a committed record. The plugin must
    # classify missing/invalid receipts as indeterminate and must not retry.
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")), flush=True)
    return 0 if result["status"] == "ok" else 2
