import contextlib
import hashlib
import io
import json
import subprocess
import unittest
from unittest.mock import patch

from safeautonomy_runtime.remote_read import (
    OperationDeadline,
    RemoteDenied,
    RemoteExecutionError,
    diagnose_remote,
    execute_remote,
    http_probe,
    proc_info,
    redact,
)


ALLOWED = ["autonomy-msk", "autonomy-pl"]


class RemoteReadTests(unittest.TestCase):
    def test_scope_allows_only_operator_configured_hosts(self):
        with patch("safeautonomy_runtime.remote_read._run_ssh") as run_ssh:
            run_ssh.return_value = subprocess.CompletedProcess(
                [], 0,
                b'LISTEN 0 65535 127.0.0.1:443 0.0.0.0:* users:(("xray",pid=42,fd=7))\n',
                b"",
            )
            result = execute_remote(
                "listener-owner", host="autonomy-pl", allowed_hosts=ALLOWED, port=443
            )
        self.assertTrue(result["found"])
        self.assertEqual(result["pid"], 42)
        self.assertEqual(result["process"], "xray")

        with self.assertRaises(RemoteDenied) as ctx:
            execute_remote("listener-owner", host="unknown-vps", allowed_hosts=ALLOWED, port=443)
        self.assertEqual(ctx.exception.denial_class, "scope_violation")

    def test_no_arbitrary_operation(self):
        with self.assertRaises(RemoteDenied) as ctx:
            execute_remote("shell", host="autonomy-pl", allowed_hosts=ALLOWED)
        self.assertEqual(ctx.exception.denial_class, "unsupported_operation")

    @patch("safeautonomy_runtime.remote_read._run_ssh")
    def test_proc_info_redacts_dynamic_secrets(self, run_ssh):
        run_ssh.side_effect = [
            subprocess.CompletedProcess([], 0, b"/usr/local/bin/xray\n", b""),
            subprocess.CompletedProcess(
                [], 0,
                b"xray\x00-config\x00/status?token=secret123\x00--password\x00cli-secret\x00",
                b"",
            ),
        ]
        result = proc_info("autonomy-pl", 42, OperationDeadline.start())
        rendered = json.dumps(result)
        self.assertNotIn("secret123", rendered)
        self.assertNotIn("cli-secret", rendered)
        self.assertIn("<REDACTED>", rendered)

    @patch("safeautonomy_runtime.remote_read._run_ssh")
    def test_http_probe_is_bounded_and_redacted(self, run_ssh):
        run_ssh.return_value = subprocess.CompletedProcess(
            [], 0,
            (
                b"HTTP/1.1 200 OK\r\n"
                b"X-Api-Key: header-secret\r\n"
                b"Set-Cookie: session=session-secret; Path=/\r\n"
                b"Content-Type: application/json\r\n\r\n"
                b'{"token":"json-secret","status":"ok"}'
            ),
            b"",
        )
        result = http_probe("autonomy-pl", 443, "/status", OperationDeadline.start())
        rendered = json.dumps(result, sort_keys=True)
        self.assertEqual(result["http_status"], 200)
        self.assertNotIn("header-secret", rendered)
        self.assertNotIn("session-secret", rendered)
        self.assertNotIn("json-secret", rendered)

    def test_redaction_preserves_secret_boundary(self):
        value = "token=abc123 Authorization: Bearer xyz987"
        redacted = redact(value)
        self.assertNotIn("abc123", redacted)
        self.assertNotIn("xyz987", redacted)
        self.assertIn("<REDACTED>", redacted)


class DiagnosticContractTests(unittest.TestCase):
    def diagnose(self, operation="listener-owner", stdout=b"", stderr=b"", code=0, **kwargs):
        parameters = {"pid": 42} if operation == "proc-info" else {"port": 443}
        if operation == "http-probe":
            parameters["path"] = "/status"
        parameters.update(kwargs)
        with patch("safeautonomy_runtime.remote_read._run_ssh") as run:
            run.return_value = subprocess.CompletedProcess([], code, stdout, stderr)
            return diagnose_remote(operation, host="autonomy-pl", allowed_hosts=ALLOWED, **parameters)

    def test_complete_negative_is_only_tcp_namespace_observation(self):
        value = self.diagnose()
        self.assertEqual(value["status"], "ok")
        self.assertIs(value["result"]["found"], False)
        self.assertTrue(value["diagnostic"]["complete"])
        self.assertIn("TCP LISTEN", value["diagnostic"]["scope"])
        self.assertIn("UDP", " ".join(value["diagnostic"]["limitations"]))
        self.assertEqual(value["authority_effect"], "none")
        self.assertEqual(value["changed"], "nothing")

    def test_access_error_with_empty_stdout_is_not_absence(self):
        value = self.diagnose(stderr=b"Permission denied token=test-secret", code=255)
        self.assertEqual(value["status"], "error")
        self.assertIsNone(value["result"])
        self.assertFalse(value["diagnostic"]["complete"])
        self.assertEqual(value["target"], {"host": "autonomy-pl", "port": 443})
        self.assertEqual(value["diagnostic"]["evidence"]["commands"][0]["exit_code"], 255)
        self.assertNotIn("test-secret", json.dumps(value))

    def test_unparseable_or_warning_output_cannot_support_absence(self):
        for stdout, stderr in [(b"usage: ss command\n", b""), (b"", b"incomplete enumeration")]:
            with self.subTest(stdout=stdout, stderr=stderr):
                value = self.diagnose(stdout=stdout, stderr=stderr)
                self.assertIsNone(value["result"]["found"])
                self.assertFalse(value["diagnostic"]["complete"])
                self.assertTrue(value["diagnostic"]["errors"])

    def test_hidden_owner_preserves_observed_listener(self):
        value = self.diagnose(stdout=b"LISTEN 0 128 127.0.0.1:443 0.0.0.0:*\n")
        self.assertIs(value["result"]["found"], True)
        self.assertIsNone(value["result"]["pid"])
        self.assertFalse(value["diagnostic"]["complete"])

    def test_multiple_owners_do_not_arbitrarily_select_one_pid(self):
        value = self.diagnose(stdout=(
            b'LISTEN 0 128 127.0.0.1:443 0.0.0.0:* users:(("a",pid=42,fd=7),("b",pid=43,fd=8))\n'))
        self.assertIsNone(value["result"]["pid"])
        self.assertEqual([o["pid"] for o in value["result"]["owners"]], [42, 43])
        self.assertTrue(value["diagnostic"]["complete"])

    def test_mixed_malformed_output_keeps_positive_measurement_but_is_partial(self):
        value = self.diagnose(stdout=(
            b'LISTEN 0 128 127.0.0.1:443 0.0.0.0:* users:(("a",pid=42,fd=7))\nbad row\n'))
        self.assertTrue(value["result"]["found"])
        self.assertFalse(value["diagnostic"]["complete"])

    def test_proc_second_read_failure_retains_only_first_observation(self):
        for failure in [subprocess.CompletedProcess([], 1, b"", b"Permission denied"),
                        RemoteExecutionError("remote operation timed out"), OSError("read failed")]:
            with self.subTest(failure=str(failure)), patch("safeautonomy_runtime.remote_read._run_ssh") as run:
                run.side_effect = [subprocess.CompletedProcess([], 0, b"/usr/bin/example\n", b""), failure]
                value = diagnose_remote("proc-info", host="autonomy-pl", allowed_hosts=ALLOWED, pid=42)
                self.assertEqual(value["result"]["executable"], "/usr/bin/example")
                self.assertIsNone(value["result"]["cmdline"])
                self.assertFalse(value["diagnostic"]["complete"])
                self.assertIn("not an atomic", " ".join(value["diagnostic"]["limitations"]))

    def test_proc_first_read_failure_does_not_establish_absence(self):
        value = self.diagnose("proc-info", code=1, stderr=b"Permission denied")
        self.assertEqual(value["status"], "error")
        self.assertIsNone(value["result"])

    def test_http_404_is_completed_http_response_not_filesystem_proof(self):
        value = self.diagnose("http-probe", stdout=b"HTTP/1.1 404 Not Found\r\n\r\nmissing")
        self.assertEqual(value["status"], "ok")
        self.assertEqual(value["result"]["http_status"], 404)
        self.assertTrue(value["diagnostic"]["complete"])
        self.assertIn("filesystem", " ".join(value["diagnostic"]["limitations"]))

    def test_http_capture_exit_63_is_partial_not_total_failure(self):
        value = self.diagnose("http-probe", code=63, stdout=b"HTTP/1.1 200 OK\r\n\r\n")
        self.assertEqual(value["status"], "ok")
        self.assertEqual(value["result"]["http_status"], 200)
        self.assertFalse(value["diagnostic"]["complete"])
        self.assertIn("http_capture_limit_reached", value["diagnostic"]["errors"])
        self.assertEqual(value["diagnostic"]["evidence"]["commands"][0]["exit_code"], 63)

    def test_http_body_status_cannot_replace_actual_status(self):
        value = self.diagnose("http-probe", stdout=b"HTTP/1.1 404 Not Found\r\n\r\nHTTP/1.1 200 OK\r\n\r\nbody")
        self.assertEqual(value["result"]["http_status"], 404)
        self.assertTrue(value["result"]["body_prefix"].startswith("HTTP/1.1 200"))

    def test_http_informational_response_requires_complete_final_headers(self):
        for suffix, complete in [(b"HTTP/1.1 200 OK\r\n\r\nbody", True),
                                 (b"HTTP/1.1 200 OK\r\n", False), (b"", False)]:
            with self.subTest(suffix=suffix):
                value = self.diagnose("http-probe", stdout=b"HTTP/1.1 100 Continue\r\n\r\n" + suffix)
                self.assertIs(value["diagnostic"]["complete"], complete)

    def test_http_missing_or_malformed_data_is_partial(self):
        for output in [b"", b"not HTTP", b"HTTP/1.1 200 OK\r\nbad-header\r\n\r\n"]:
            with self.subTest(output=output):
                value = self.diagnose("http-probe", stdout=output)
                self.assertFalse(value["diagnostic"]["complete"])
                self.assertTrue(value["diagnostic"]["errors"])

    def test_http_prefix_is_partial_and_redacted_byte_count_matches(self):
        value = self.diagnose("http-probe", stdout=b"HTTP/1.1 200 OK\r\n\r\n" + b"x" * 301)
        self.assertFalse(value["diagnostic"]["complete"])
        value = self.diagnose("http-probe", stdout=b'HTTP/1.1 200 OK\r\n\r\n{"token":"test-secret"}')
        self.assertNotIn("test-secret", json.dumps(value))
        self.assertEqual(value["result"]["body_prefix_bytes"], len(value["result"]["body_prefix"].encode()))

    def test_timeout_is_unknown_and_scope_denial_runs_no_command(self):
        with patch("safeautonomy_runtime.remote_read._run_ssh", side_effect=RemoteExecutionError("remote operation timed out")):
            value = diagnose_remote("listener-owner", host="autonomy-pl", allowed_hosts=ALLOWED, port=443)
        self.assertEqual(value["status"], "error")
        self.assertIsNone(value["result"])
        with patch("safeautonomy_runtime.remote_read._run_ssh") as run:
            value = diagnose_remote("listener-owner", host="unknown", allowed_hosts=ALLOWED, port=443)
            run.assert_not_called()
        self.assertEqual(value["status"], "denied")
        self.assertFalse(value["diagnostic"]["complete"])

    def test_evidence_binds_target_time_and_measurements_without_claiming_current_version(self):
        from datetime import datetime, timezone
        with patch("safeautonomy_runtime.remote_read.datetime") as clock:
            clock.now.return_value = datetime(2020, 1, 1, tzinfo=timezone.utc)
            first = self.diagnose(port=443)["diagnostic"]
            other = self.diagnose(port=444)["diagnostic"]
        self.assertTrue(first["observed_at"].startswith("2020-01-01"))
        self.assertIn("later state", first["validity"])
        self.assertIsNone(first["checked_version"])
        self.assertNotEqual(first["evidence_reference"], other["evidence_reference"])
        digest = hashlib.sha256(json.dumps(first["evidence"], ensure_ascii=False, sort_keys=True,
                                          separators=(",", ":")).encode()).hexdigest()
        self.assertEqual(first["evidence_reference"], "sha256:" + digest)

    def test_cli_preserves_diagnostic_envelope_and_existing_exit_codes(self):
        from safeautonomy_runtime.cli import main
        for host, remote_code, exit_code, status in [
                ("autonomy-pl", 0, 0, "ok"), ("autonomy-pl", 255, 3, "error"),
                ("unknown", 0, 2, "denied")]:
            with self.subTest(status=status), patch("safeautonomy_runtime.remote_read._run_ssh") as run:
                run.return_value = subprocess.CompletedProcess([], remote_code, b"", b"")
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    code = main(["listener-owner", "--allowed-host", "autonomy-pl", "--host", host, "--port", "443"])
                self.assertEqual(code, exit_code)
                value = json.loads(output.getvalue())
                self.assertEqual(value["status"], status)
                self.assertEqual(value["diagnostic"]["outcome"], status)
                self.assertEqual(value["authority_effect"], "none")




class ProcessIdentityTests(unittest.TestCase):
    """PID reuse / host reboot evidence is checked before and after process reads."""

    BOOT = "12345678-1234-4234-8234-123456789abc"

    @classmethod
    def identity_bytes(cls, pid=42, ticks=9000, boot=None):
        stat = f"{pid} (xray worker) S " + " ".join(["1"] * 18 + [str(ticks)] + ["0"] * 4)
        return (stat + "\n" + (boot or cls.BOOT) + "\n").encode()

    @staticmethod
    def good(stdout):
        return subprocess.CompletedProcess([], 0, stdout, b"")

    @patch("safeautonomy_runtime.remote_read._run_ssh")
    def test_listener_returns_boot_scoped_process_identity(self, ssh):
        ssh.side_effect = [
            self.good(b'LISTEN 0 128 127.0.0.1:443 0.0.0.0:* users:(("xray",pid=42,fd=7))\n'),
            self.good(self.identity_bytes()),
        ]
        value=diagnose_remote("listener-owner",host="autonomy-pl",allowed_hosts=ALLOWED,port=443)
        self.assertEqual(value["status"],"ok")
        self.assertTrue(value["diagnostic"]["complete"])
        self.assertEqual(value["result"]["process_identity"],{"boot_id":self.BOOT,"starttime_ticks":"9000"})

    @patch("safeautonomy_runtime.remote_read._run_ssh")
    def test_mismatched_reused_pid_is_rejected_before_executable_read(self, ssh):
        ssh.return_value=self.good(self.identity_bytes(ticks=9010))
        with self.assertRaises(RemoteDenied):
            proc_info("autonomy-pl",42,OperationDeadline.start(),
                expected_identity={"boot_id":self.BOOT,"starttime_ticks":"9000"})
        self.assertEqual(ssh.call_count,1)

    @patch("safeautonomy_runtime.remote_read._run_ssh")
    def test_process_identity_must_remain_same_after_both_reads(self, ssh):
        expected={"boot_id":self.BOOT,"starttime_ticks":"9000"}
        ssh.side_effect=[
            self.good(self.identity_bytes()),
            self.good(b"/usr/local/bin/xray\n"),
            self.good(b"xray\0run\0"),
            self.good(self.identity_bytes()),
        ]
        result=proc_info("autonomy-pl",42,OperationDeadline.start(),expected_identity=expected)
        self.assertEqual(result["process_identity"],expected)
        self.assertTrue(result["_observation"]["complete"])
        self.assertEqual(ssh.call_count,4)

    @patch("safeautonomy_runtime.remote_read._run_ssh")
    def test_pid_reuse_during_second_read_is_not_reported_as_success(self, ssh):
        expected={"boot_id":self.BOOT,"starttime_ticks":"9000"}
        ssh.side_effect=[
            self.good(self.identity_bytes()),
            self.good(b"/usr/local/bin/xray\n"),
            self.good(b"xray\0run\0"),
            self.good(self.identity_bytes(ticks=9010)),
        ]
        with self.assertRaises(RemoteDenied):
            proc_info("autonomy-pl",42,OperationDeadline.start(),expected_identity=expected)

    @patch("safeautonomy_runtime.remote_read._run_ssh")
    def test_listener_without_readable_identity_is_partial(self, ssh):
        ssh.side_effect=[
            self.good(b'LISTEN 0 128 127.0.0.1:443 0.0.0.0:* users:(("xray",pid=42,fd=7))\n'),
            self.good(b"invalid proc stat\n"+self.BOOT.encode()+b"\n"),
        ]
        value=diagnose_remote("listener-owner",host="autonomy-pl",allowed_hosts=ALLOWED,port=443)
        self.assertEqual(value["result"]["pid"],42)
        self.assertIsNone(value["result"]["process_identity"])
        self.assertFalse(value["diagnostic"]["complete"])

    def test_cli_derived_process_identity_is_checked_and_not_model_parameter(self):
        from safeautonomy_runtime.cli import main
        expected={"boot_id":self.BOOT,"starttime_ticks":"9000"}
        args=["proc-info","--allowed-host","autonomy-pl","--host","autonomy-pl","--pid","42",
              "--expected-boot-id",self.BOOT,"--expected-starttime","9000"]
        with patch("safeautonomy_runtime.remote_read._run_ssh") as ssh:
            ssh.side_effect=[
                self.good(self.identity_bytes(ticks=9001)),
            ]
            output=io.StringIO()
            with contextlib.redirect_stdout(output):
                rc=main(args)
        value=json.loads(output.getvalue())
        self.assertEqual(rc,2)
        self.assertEqual(value["status"],"denied")
        self.assertEqual(value["denial_class"],"identity_mismatch")
        self.assertEqual(ssh.call_count,1)

    def test_cli_partial_process_identity_arguments_fail_closed_without_ssh(self):
        from safeautonomy_runtime.cli import main
        with patch("safeautonomy_runtime.remote_read._run_ssh") as ssh:
            output=io.StringIO()
            with contextlib.redirect_stdout(output):
                rc=main(["proc-info","--allowed-host","autonomy-pl","--host","autonomy-pl",
                         "--pid","42","--expected-boot-id",self.BOOT])
        self.assertEqual(rc,2)
        self.assertEqual(json.loads(output.getvalue())["status"],"denied")
        ssh.assert_not_called()


    @patch("safeautonomy_runtime.remote_read._run_ssh")
    def test_host_reboot_identity_change_denies_before_read(self, ssh):
        ssh.return_value=self.good(self.identity_bytes(
            boot="abcdef12-abcd-4cde-8abc-abcdef123456"))
        with self.assertRaises(RemoteDenied):
            proc_info("autonomy-pl",42,OperationDeadline.start(),
                expected_identity={"boot_id":self.BOOT,"starttime_ticks":"9000"})
        ssh.assert_called_once()

if __name__ == "__main__":
    unittest.main()
