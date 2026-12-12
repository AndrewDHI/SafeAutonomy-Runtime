"""Typed read-only remote diagnostics for SafeAutonomy Runtime v3.

OpenClaw/Qwen runtime only.

This module intentionally exposes no arbitrary shell. The caller chooses only
from fixed read-only operations; the operator-configured SSH host allowlist is
validated again inside Runtime v3. There is no expiring run budget for these
standing read-only diagnostics. Per-call execution remains bounded by fixed
command templates, timeouts, output limits and secret redaction.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import selectors
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Sequence


HOST_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
PATH_RE = re.compile(r"^/[A-Za-z0-9._~%/-]*$")
MAX_CAPTURE_BYTES = 64 * 1024
OPERATION_TIMEOUT_SECONDS = 30.0

SECRET_PATTERNS = (
    re.compile(
        r"(?i)(?<![-\w])(\b(?:token|password|passwd|secret|api[_-]?key)\b\s*[=:]\s*)"
        r"([^\s&;]+)"
    ),
    re.compile(r"(?i)(\bAuthorization\s*:\s*Bearer\s+)([^\s]+)"),
    re.compile(r"(?i)([?&](?:token|api[_-]?key|secret)=)([^&\s]+)"),
)
QUOTED_SECRET_VALUE_START = re.compile(
    r'''(?i)(["'](?:token|password|passwd|secret|api[_-]?key)["']\s*:\s*)(["'])'''
)
CLI_SECRET_VALUE_START = re.compile(
    r"(?i)(?<![A-Za-z0-9_-])(--(?:token|password|passwd|secret|api[_-]?key)(?:=|\s+))"
)
SENSITIVE_ARG_OPTIONS = frozenset(
    {"--token", "--password", "--passwd", "--secret", "--api-key", "--api_key"}
)
SENSITIVE_HTTP_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "x-auth-token",
        "x-access-token",
    }
)


class RemoteDenied(ValueError):
    def __init__(self, message: str, denial_class: str = "scope_violation") -> None:
        super().__init__(message)
        self.denial_class = denial_class


class RemoteExecutionError(RuntimeError):
    def __init__(self, message: str, command: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.command = command


@dataclass(frozen=True, slots=True)
class OperationDeadline:
    monotonic_deadline: float

    @classmethod
    def start(cls) -> "OperationDeadline":
        return cls(time.monotonic() + OPERATION_TIMEOUT_SECONDS)

    def remaining(self) -> float:
        remaining = self.monotonic_deadline - time.monotonic()
        if remaining <= 0:
            raise RemoteExecutionError("remote operation timed out")
        return remaining


def _validate_host(host: str) -> None:
    if not HOST_RE.fullmatch(host):
        raise RemoteDenied("invalid host alias", "invalid_request")


def validate_scope(host: str, allowed_hosts: Sequence[str]) -> tuple[str, ...]:
    _validate_host(host)
    if not allowed_hosts:
        raise RemoteDenied("operator host scope is empty", "invalid_configuration")
    normalized: list[str] = []
    seen: set[str] = set()
    for candidate in allowed_hosts:
        _validate_host(candidate)
        if candidate not in seen:
            seen.add(candidate)
            normalized.append(candidate)
    if host not in seen:
        raise RemoteDenied("host is outside operator-configured scope", "scope_violation")
    return tuple(normalized)


def _validate_port(port: int) -> None:
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise RemoteDenied("port must be between 1 and 65535", "invalid_request")


def _validate_pid(pid: int) -> None:
    if isinstance(pid, bool) or not isinstance(pid, int) or not 1 <= pid <= 2_147_483_647:
        raise RemoteDenied("pid is invalid", "invalid_request")


def _validate_path(path: str) -> None:
    if not isinstance(path, str) or len(path) > 512 or not PATH_RE.fullmatch(path):
        raise RemoteDenied("HTTP path is invalid", "invalid_request")


def _redact_delimited_secret_values(text: str, start_pattern: re.Pattern[str]) -> str:
    parts: list[str] = []
    cursor = 0
    while True:
        match = start_pattern.search(text, cursor)
        if match is None:
            parts.append(text[cursor:])
            return "".join(parts)

        parts.append(text[cursor:match.end()])
        value_start = match.end()
        quote = match.group(match.lastindex or 1)
        index = value_start
        while index < len(text):
            char = text[index]
            if char == "\\":
                index += 2
                continue
            if char == quote:
                parts.append("<REDACTED>")
                parts.append(quote)
                cursor = index + 1
                break
            index += 1
        else:
            parts.append("<REDACTED>")
            return "".join(parts)


def _redact_cli_secret_values(text: str) -> str:
    if any(marker in text for marker in ("\\", "$", "`")):
        return "<REDACTED>"
    detection_text = text.replace("'", "").replace('"', "")
    if (
        CLI_SECRET_VALUE_START.search(text) is not None
        or CLI_SECRET_VALUE_START.search(detection_text) is not None
    ):
        return "<REDACTED>"
    return text


def redact(text: str) -> str:
    redacted = _redact_delimited_secret_values(text, QUOTED_SECRET_VALUE_START)
    redacted = _redact_cli_secret_values(redacted)
    for pattern in SECRET_PATTERNS:
        redacted = pattern.sub(lambda match: match.group(1) + "<REDACTED>", redacted)
    return redacted


def _redact_argv(argv: Sequence[str]) -> tuple[str, ...]:
    redacted: list[str] = []
    index = 0
    while index < len(argv):
        argument = argv[index]
        lowered = argument.lower()
        if lowered in SENSITIVE_ARG_OPTIONS:
            redacted.append(argument)
            if index + 1 < len(argv):
                redacted.append("<REDACTED>")
                index += 2
                continue
            index += 1
            continue

        matched_option = next(
            (option for option in SENSITIVE_ARG_OPTIONS if lowered.startswith(option + "=")),
            None,
        )
        if matched_option is not None:
            redacted.append(argument[: len(matched_option) + 1] + "<REDACTED>")
        else:
            redacted.append(redact(argument))
        index += 1
    return tuple(redacted)


def _redact_http_header(name: str, value: str) -> str:
    if name.strip().lower() in SENSITIVE_HTTP_HEADERS:
        return "<REDACTED>"
    return redact(value)


def _stop_process(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=0.2)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def _run_bounded_process(
    argv: Sequence[str],
    timeout: float,
) -> subprocess.CompletedProcess[bytes]:
    try:
        process = subprocess.Popen(
            list(argv),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except OSError as error:
        detail = error.strerror or error.__class__.__name__
        raise RemoteExecutionError(f"bounded process failed to start: {detail}") from error

    if process.stdout is None or process.stderr is None:
        _stop_process(process)
        raise RemoteExecutionError("bounded process capture unavailable")

    selector = selectors.DefaultSelector()
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    streams = {"stdout": process.stdout, "stderr": process.stderr}
    for name, stream in streams.items():
        selector.register(stream, selectors.EVENT_READ, data=name)

    deadline = time.monotonic() + max(0.001, timeout)
    try:
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _stop_process(process)
                raise RemoteExecutionError("remote operation timed out")
            events = selector.select(timeout=remaining)
            if not events:
                _stop_process(process)
                raise RemoteExecutionError("remote operation timed out")

            for key, _ in events:
                name = key.data
                buffer = buffers[name]
                stream = key.fileobj
                read_size = min(8192, MAX_CAPTURE_BYTES + 1 - len(buffer))
                chunk = os.read(stream.fileno(), max(1, read_size))
                if not chunk:
                    selector.unregister(stream)
                    stream.close()
                    continue
                buffer.extend(chunk)
                if len(buffer) > MAX_CAPTURE_BYTES:
                    _stop_process(process)
                    raise RemoteExecutionError("remote output exceeded capture limit")

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _stop_process(process)
            raise RemoteExecutionError("remote operation timed out")
        try:
            returncode = process.wait(timeout=remaining)
        except subprocess.TimeoutExpired as error:
            _stop_process(process)
            raise RemoteExecutionError("remote operation timed out") from error
    finally:
        selector.close()
        for stream in streams.values():
            if not stream.closed:
                stream.close()

    return subprocess.CompletedProcess(
        list(argv), returncode, bytes(buffers["stdout"]), bytes(buffers["stderr"])
    )


def _run_ssh(host: str, remote_argv: Sequence[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
    _validate_host(host)
    return _run_bounded_process(
        [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=10",
            "--",
            host,
            *remote_argv,
        ],
        timeout,
    )


def _decode(value: bytes) -> str:
    return value.decode("utf-8", "replace")


def _compact_error(completed: subprocess.CompletedProcess[bytes]) -> str:
    stderr = redact(_decode(completed.stderr).strip())
    stdout = redact(_decode(completed.stdout).strip())
    detail = stderr or stdout or "no output"
    return f"remote command failed with exit {completed.returncode}: {detail[:1000]}"


def _split_http_response(output: str) -> tuple[str, str, bool]:
    normalized = output.replace("\r\n", "\n")
    while normalized.startswith("HTTP/"):
        header, separator, body = normalized.partition("\n\n")
        match = re.match(r"HTTP/\S+\s+([1-5]\d{2})(?:\s|$)", header)
        if not match:
            return "", normalized, False
        if int(match.group(1)) < 200 and separator and body.startswith("HTTP/"):
            normalized = body
            continue
        return header, body, bool(separator)
    return "", normalized, False


def _observation(result: dict[str, Any], *, complete: bool = True,
                 errors: Sequence[str] = (), commands: Sequence[dict[str, Any]] = (),
                 limitations: Sequence[str] = ()) -> dict[str, Any]:
    """Internal measurement metadata; never an action-safety verdict."""
    return {**result, "_observation": {"complete": complete, "errors": list(errors),
            "commands": list(commands), "limitations": list(limitations)}}


def _command_evidence(argv: Sequence[str], completed: subprocess.CompletedProcess[bytes]) -> dict[str, Any]:
    return {"argv": list(argv), "exit_code": completed.returncode,
            "stderr_present": bool(completed.stderr.strip())}


BOOT_ID_RE = re.compile(r"^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$")
TICKS_RE = re.compile(r"^[1-9][0-9]{0,19}$")


def _process_identity(host: str, pid: int, deadline: OperationDeadline
                      ) -> tuple[dict[str, str], dict[str, Any]]:
    """Read a bounded Linux boot ID + /proc/PID/stat starttime (field 22).

    These are observations, not authorization or an atomic process handle.
    The fixed command has no shell interpolation; parsing fails closed.
    """
    _validate_pid(pid)
    argv = ["cat", f"/proc/{pid}/stat", "/proc/sys/kernel/random/boot_id"]
    completed = _run_ssh(host, argv, timeout=deadline.remaining())
    command = _command_evidence(argv, completed)
    if completed.returncode != 0 or completed.stderr.strip():
        raise RemoteExecutionError("process_identity_read_unavailable", command)
    raw = _decode(completed.stdout).rstrip("\n")
    stat, separator, boot_id = raw.rpartition("\n")
    if not separator or not BOOT_ID_RE.fullmatch(boot_id) or not stat.startswith(f"{pid} ("):
        raise RemoteExecutionError("process_identity_malformed", command)
    closing = stat.rfind(") ")
    if closing <= len(str(pid)) + 2:
        raise RemoteExecutionError("process_identity_malformed", command)
    fields = stat[closing + 2:].split()
    if len(fields) < 20 or len(fields[0]) != 1 or not fields[0].isalpha() or not TICKS_RE.fullmatch(fields[19]):
        raise RemoteExecutionError("process_identity_malformed", command)
    return {"boot_id": boot_id, "starttime_ticks": fields[19]}, command


def _validated_expected_identity(expected: dict[str, str]) -> dict[str, str]:
    if (not isinstance(expected, dict) or set(expected) != {"boot_id", "starttime_ticks"} or
            not isinstance(expected["boot_id"], str) or
            not isinstance(expected["starttime_ticks"], str) or
            not BOOT_ID_RE.fullmatch(expected["boot_id"]) or
            not TICKS_RE.fullmatch(expected["starttime_ticks"])):
        raise RemoteDenied("expected process identity is invalid", "invalid_request")
    return expected


def listener_owner(host: str, port: int, deadline: OperationDeadline) -> dict[str, Any]:
    _validate_port(port)
    completed = _run_ssh(host, ["ss", "-H", "-ltnp"], timeout=deadline.remaining())
    text = _decode(completed.stdout)
    if completed.returncode != 0:
        raise RemoteExecutionError(_compact_error(completed), _command_evidence(["ss", "-H", "-ltnp"], completed))

    matches: list[str] = []
    malformed = False
    suffix = f":{port}"
    for line in text.splitlines():
        if not line.strip():
            continue
        columns = line.split()
        if (len(columns) < 5 or columns[0] != "LISTEN"
                or not columns[1].isdigit() or not columns[2].isdigit()
                or not re.fullmatch(r".+:\d+", columns[3])):
            malformed = True
            continue
        if columns[3].endswith(suffix):
            matches.append(line)

    errors = (["unrecognized_listener_output"] if malformed else [])
    if completed.stderr.strip():
        errors.append("listener_command_warning: " + redact(_decode(completed.stderr))[:1000])
    command = _command_evidence(["ss", "-H", "-ltnp"], completed)
    if not matches:
        # Only a successful, parseable, warning-free enumeration supports absence.
        return _observation({"found": None if errors else False, "pid": None, "process": None},
                            complete=not errors, errors=errors, commands=[command])

    owners = set()
    missing_owner = False
    for line in matches:
        reported = re.findall(r'\("([^\"]+)",pid=(\d+)', line)
        if not reported:
            missing_owner = True
        owners.update((int(pid), redact(name)) for name, pid in reported)
    if missing_owner:
        errors.append("listener_owner_not_reported")
    clipped_owners = len(owners) > 32 or any(len(name) > 256 for _, name in owners)
    if clipped_owners:
        errors.append("reported_owners_truncated")
    one = next(iter(owners)) if len(owners) == 1 and not missing_owner else None
    process_identity = None
    commands = [command]
    if one is not None and not errors:
        try:
            process_identity, identity_command = _process_identity(host, one[0], deadline)
            commands.append(identity_command)
        except (RemoteExecutionError, OSError):
            errors.append("process_identity_not_observed")
    return _observation({
        "found": True,
        "pid": one[0] if one else None,
        "process": one[1] if one and not clipped_owners else None,
        "process_identity": process_identity,
        "owners": [{"pid": pid, "process": name[:256]} for pid, name in sorted(owners)[:32]],
        "listener_count": len(matches),
        "listener": redact(matches[0])[:1000],
    }, complete=not errors, errors=errors, commands=commands,
       limitations=["owners contains only process identities reported by ss; hidden owners are not excluded",
                    "PID/starttime ticks are an observation, not an atomic process handle"])


def proc_info(host: str, pid: int, deadline: OperationDeadline, *,
              expected_identity: dict[str, str] | None = None) -> dict[str, Any]:
    _validate_pid(pid)
    verified_identity = None
    identity_commands: list[dict[str, Any]] = []
    if expected_identity is not None:
        expected_identity = _validated_expected_identity(expected_identity)
        verified_identity, command = _process_identity(host, pid, deadline)
        identity_commands.append(command)
        if verified_identity != expected_identity:
            raise RemoteDenied("observed PID now belongs to a different process", "identity_mismatch")
    exe = _run_ssh(host, ["readlink", f"/proc/{pid}/exe"], timeout=deadline.remaining())
    if exe.returncode != 0:
        raise RemoteExecutionError(_compact_error(exe), _command_evidence(["readlink", f"/proc/{pid}/exe"], exe))
    executable = redact(_decode(exe.stdout).strip())
    if not executable or len(executable) > 4096:
        raise RemoteExecutionError("executable observation is empty or exceeds its bound; process identity is not established")
    commands = [*identity_commands, _command_evidence(["readlink", f"/proc/{pid}/exe"], exe)]
    errors = (["executable_command_warning: " + redact(_decode(exe.stderr))[:1000]]
              if exe.stderr.strip() else [])
    try:
        cmdline = _run_ssh(host, ["cat", f"/proc/{pid}/cmdline"], timeout=deadline.remaining())
        commands.append(_command_evidence(["cat", f"/proc/{pid}/cmdline"], cmdline))
        if cmdline.returncode != 0:
            raise RemoteExecutionError(_compact_error(cmdline))
    except (RemoteExecutionError, OSError) as exc:
        return _observation({"pid": pid, "executable": executable, "cmdline": None},
                            complete=False, errors=[*errors, redact(str(exc))[:1000]], commands=commands)
    raw_argv = tuple(_decode(part) for part in cmdline.stdout.split(b"\x00") if part)
    command = " ".join(_redact_argv(raw_argv)).strip()
    if cmdline.stderr.strip():
        errors.append("cmdline_command_warning: " + redact(_decode(cmdline.stderr))[:1000])
    if expected_identity is not None:
        current_identity, identity_command = _process_identity(host, pid, deadline)
        commands.append(identity_command)
        if current_identity != expected_identity:
            raise RemoteDenied("observed PID changed during process inspection", "identity_mismatch")
    truncated = len(command) > 4000
    return _observation({"pid": pid, "executable": executable, "cmdline": command[:4000],
                         "process_identity": verified_identity},
                        complete=not errors and not truncated, errors=errors, commands=commands,
                        limitations=["command line output truncated"] if truncated else [])


def http_probe(host: str, port: int, path: str, deadline: OperationDeadline) -> dict[str, Any]:
    _validate_port(port)
    _validate_path(path)
    url = f"http://127.0.0.1:{port}{path}"
    argv = [
        "curl", "-sS", "-i", "--max-time", "5", "--max-filesize", "4096",
        "--request", "GET", url,
    ]
    completed = _run_ssh(host, argv, timeout=min(deadline.remaining(), 8.0))
    output = _decode(completed.stdout)
    if completed.returncode not in {0, 63}:
        raise RemoteExecutionError(_compact_error(completed), _command_evidence(argv, completed))

    headers_text, body, headers_complete = _split_http_response(output)
    header_lines = [line for line in headers_text.splitlines() if line]
    status_line = header_lines[0] if header_lines else ""
    status_match = re.match(r"HTTP/\S+\s+([1-5]\d{2})(?:\s+(.*))?$", status_line)
    headers: dict[str, str] = {}
    clipped_headers = False
    for line in header_lines[1:33]:
        if ":" not in line:
            continue
        name, value = line.split(":", 1)
        clean_name = name.strip()
        clean_value = _redact_http_header(clean_name, value.strip())
        clipped_headers |= len(clean_name) > 128 or len(clean_value) > 1024
        headers[clean_name[:128]] = clean_value[:1024]

    errors = []
    if completed.returncode == 63:
        errors.append("http_capture_limit_reached")
    elif completed.stderr.strip():
        errors.append("http_command_warning: " + redact(_decode(completed.stderr))[:1000])
    if not status_match:
        errors.append("http_status_not_observed")
    if not headers_complete:
        errors.append("http_headers_incomplete")
    if status_match and int(status_match.group(1)) < 200:
        errors.append("http_final_response_not_observed")
    if any(":" not in line for line in header_lines[1:]):
        errors.append("unrecognized_http_header")
    truncated = len(body) > 300 or len(header_lines) > 33 or clipped_headers
    body_prefix = redact(body)[:300]
    return _observation({
        "url": url,
        "http_status": int(status_match.group(1)) if status_match else None,
        "status_line": redact(status_line)[:500],
        "headers": headers,
        "body_prefix": body_prefix,
        "body_prefix_bytes": len(body_prefix.encode("utf-8", "replace")),
    }, complete=not errors and not truncated, errors=errors,
       commands=[_command_evidence(argv, completed)],
       limitations=["returned HTTP headers/body are a prefix"] if truncated else [])


def diagnose_remote(operation: str, *, host: str, allowed_hosts: Sequence[str],
                    port: int | None = None, pid: int | None = None,
                    path: str | None = None, expected_identity: dict[str, str] | None = None) -> dict[str, Any]:
    """Enrich the existing ok/error/denied result; no second verdict or new tool."""
    started = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    target = None
    result = None
    status = "ok"
    reason = None
    denial_class = None
    detail = {"complete": False, "errors": [], "commands": [], "limitations": []}
    contracts = {
        "listener-owner": ("read_listener_owner", "TCP LISTEN sockets visible in the SSH account's network namespace",
                           ["UDP and other network namespaces are not checked", "missing PID does not mean no process"]),
        "proc-info": ("read_process_info", "executable link and bounded command line for one PID",
                      ["process identity is checked around reads only with a host-bound expectation; these snapshots are not an atomic process-identity handle"]),
        "http-probe": ("read_http_endpoint", "one bounded HTTP GET over TCP to remote loopback at the requested path",
                       ["HTTP status is not service health or filesystem existence; UDP and other endpoints are not checked"]),
    }
    effect, scope, limitations = contracts.get(operation, (None, "not checked", []))
    try:
        validate_scope(host, allowed_hosts)
        if operation == "listener-owner":
            _validate_port(port)
            target = {"host": host, "port": port}
        elif operation == "proc-info":
            _validate_pid(pid)
            target = {"host": host, "pid": pid}
        elif operation == "http-probe":
            _validate_port(port)
            _validate_path(path)
            target = {"host": host, "port": port, "path": path}
        else:
            raise RemoteDenied("unsupported remote operation", "unsupported_operation")
        result = execute_remote(operation, host=host, allowed_hosts=allowed_hosts,
                                port=port, pid=pid, path=path, expected_identity=expected_identity)
        detail = result.pop("_observation")
    except RemoteDenied as exc:
        status, reason, denial_class = "denied", str(exc), exc.denial_class
    except (RemoteExecutionError, OSError) as exc:
        status, reason = "error", redact(str(exc))[:1000]
        if isinstance(exc, RemoteExecutionError) and exc.command is not None:
            detail["commands"].append(exc.command)
    if reason:
        detail["errors"] = [reason]
    observed = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    evidence = {"operation": operation, "target": target, "started_at": started, "observed_at": observed,
                "outcome": status, "result": result, **detail}
    digest = hashlib.sha256(json.dumps(evidence, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":")).encode()).hexdigest()
    diagnostic = {
        "contract": "safeautonomy.remote-read.v1", "outcome": status,
        "scope": scope, "target": target, "started_at": started, "observed_at": observed,
        "complete": detail["complete"], "errors": detail["errors"],
        "checked_version": None,
        "validity": "observation interval only; later state and object-version equivalence are not established",
        "limitations": [*limitations, *detail["limitations"]],
        "evidence_reference": "sha256:" + digest, "evidence": evidence,
        "evidence_note": "inline sanitized measurements; digest identifies content, not authenticity; raw streams are not retained",
        "meaning": ("No object-absence conclusion: the requested check did not complete."
                    if status != "ok" else
                    "Partial observation: only populated measured fields are supported; missing fields are unknown."
                    if not detail["complete"] else
                    "Completed only within the declared scope and observation interval; inspect the measured result."),
    }
    return {"status": status, "operation": operation, "effect": effect, "target": target,
            "scope": "operator_configured_host_allowlist", "result": result, "diagnostic": diagnostic,
            **({"reason": reason} if reason else {}),
            **({"denial_class": denial_class} if denial_class else {}),
            "authority_effect": "none", "changed": "nothing"}


def execute_remote(
    operation: str,
    *,
    host: str,
    allowed_hosts: Sequence[str],
    port: int | None = None,
    pid: int | None = None,
    path: str | None = None,
    expected_identity: dict[str, str] | None = None,
) -> dict[str, Any]:
    validate_scope(host, allowed_hosts)
    deadline = OperationDeadline.start()

    if operation == "listener-owner":
        if port is None:
            raise RemoteDenied("port is required", "invalid_request")
        return listener_owner(host, port, deadline)
    if operation == "proc-info":
        if pid is None:
            raise RemoteDenied("pid is required", "invalid_request")
        return proc_info(host, pid, deadline, expected_identity=expected_identity)
    if operation == "http-probe":
        if port is None or path is None:
            raise RemoteDenied("port and path are required", "invalid_request")
        return http_probe(host, port, path, deadline)
    raise RemoteDenied("unsupported remote operation", "unsupported_operation")
