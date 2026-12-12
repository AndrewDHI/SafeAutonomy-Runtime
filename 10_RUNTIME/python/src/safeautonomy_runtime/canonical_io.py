"""Safe canonical file access for SafeAutonomy Runtime v3.

OpenClaw/Qwen runtime only.

This module provides bounded, symlink-resistant reads from the operator-selected
SafeAutonomy authority root. It grants no authority and performs no execution.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import stat
from typing import Any


FENCE_PREFIXES = ("```", "~~~", " ```", " ~~~", "  ```", "  ~~~", "   ```", "   ~~~")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
IDENTIFIER_RE = re.compile(r"^[a-z][a-z0-9_]*$")
HEADING_RE = re.compile(r"^#{1,6} [^\r\n]+$")
SECRET_RE = re.compile(
    r"-----BEGIN (?:[A-Z ]*PRIVATE KEY)-----|\bsk-[A-Za-z0-9_-]{20,}|"
    r"(?im:^\s*(?:api[_-]?key|token|password|secret)\s*[:=]\s*\S+)"
)


class ContextDenied(Exception):
    """Fail-closed canonical-context denial."""

    def __init__(
        self,
        message: str,
        denial_class: str = "precondition_failed",
    ) -> None:
        super().__init__(message)
        self.denial_class = denial_class


def require(
    condition: bool,
    message: str,
    denial_class: str = "precondition_failed",
) -> None:
    if not condition:
        raise ContextDenied(message, denial_class)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def strict_json(raw: bytes) -> dict[str, Any]:
    require(len(raw) <= 65_536, "canonical policy JSON is too large")

    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, value in items:
            require(key not in out, "duplicate key in canonical policy")
            out[key] = value
        return out

    def nonfinite(_: str) -> None:
        raise ContextDenied("non-finite value in canonical policy")

    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=pairs,
            parse_constant=nonfinite,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ContextDenied("invalid canonical policy JSON") from exc

    require(isinstance(value, dict), "canonical policy must be a JSON object")
    return value


def validate_relative_path(value: Any) -> str:
    require(
        isinstance(value, str) and value and value == value.strip(),
        "invalid canonical path",
    )
    require(
        "\\" not in value and not value.startswith("/"),
        "invalid canonical path",
    )

    parts = value.split("/")
    require(
        all(
            part not in {"", ".", "..", ".git"} and not part.startswith(".")
            for part in parts
        ),
        "protected canonical path",
        "scope_violation",
    )
    require(
        not any(
            part in {"id_rsa", "id_ed25519"}
            or part.lower().endswith((".pem", ".key", ".p12", ".pfx", ".sqlite"))
            for part in parts
        ),
        "protected canonical path",
        "scope_violation",
    )
    return value


def open_regular(authority_root: str | os.PathLike[str], relative: str) -> bytes:
    """Read one bounded regular file without following path symlinks."""

    relative = validate_relative_path(relative)
    root = Path(authority_root)

    require(
        root.is_absolute() and root.is_dir() and not root.is_symlink(),
        "invalid authority root",
    )

    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parts = relative.split("/")
        for part in parts[:-1]:
            nxt = os.open(
                part,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                dir_fd=fd,
            )
            os.close(fd)
            fd = nxt

        target = os.open(
            parts[-1],
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=fd,
        )
        try:
            info = os.fstat(target)
            require(
                stat.S_ISREG(info.st_mode),
                "canonical target is not a regular file",
            )
            with os.fdopen(target, "rb", closefd=False) as stream:
                data = stream.read()
            try:
                data.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ContextDenied("canonical file is not UTF-8 text") from exc
            return data
        finally:
            os.close(target)
    except FileNotFoundError as exc:
        raise ContextDenied(
            "canonical file is missing",
            "stale_policy",
        ) from exc
    except OSError as exc:
        raise ContextDenied(
            "canonical file cannot be read",
            "precondition_failed",
        ) from exc
    finally:
        os.close(fd)


def reject_secret_like(data: bytes) -> None:
    text = data.decode("utf-8")
    require(
        SECRET_RE.search(text) is None,
        "secret-like canonical content blocked",
        "precondition_failed",
    )


@lru_cache(maxsize=32)
def _heading_sections_cached(data: bytes) -> tuple[tuple[str, str, int], ...]:
    """Return Markdown heading sections while ignoring fenced code blocks."""

    lines = data.decode("utf-8").splitlines(keepends=True)
    headings: list[tuple[int, str]] = []
    fence: str | None = None

    for index, line in enumerate(lines):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line) if line.startswith(FENCE_PREFIXES) else None
        if marker:
            token = marker.group(1)
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence):
                fence = None
            continue

        if fence is None and line.startswith("##") and re.match(r"^#{2,6} ", line):
            headings.append((index, line.rstrip("\r\n")))

    result: list[dict[str, Any]] = []
    for position, (start, heading) in enumerate(headings):
        depth = len(heading.split(" ", 1)[0])
        end = len(lines)
        for candidate_start, candidate_heading in headings[position + 1 :]:
            candidate_depth = len(candidate_heading.split(" ", 1)[0])
            if candidate_depth <= depth:
                end = candidate_start
                break

        text = "".join(lines[start:end])
        result.append(
            {
                "heading": heading,
                "text": text,
                "bytes": len(text.encode("utf-8")),
            }
        )
    return tuple((item["heading"], item["text"], item["bytes"]) for item in result)


def heading_sections(data: bytes) -> list[dict[str, Any]]:
    """Return fresh mutable section records from a byte-exact cached parse.

    The caller still reads and authenticates current bytes on every request.
    Only pure parsing of identical bytes is memoized; no file/path cache.
    """
    return [
        {"heading": heading, "text": text, "bytes": size}
        for heading, text, size in _heading_sections_cached(data)
    ]
