"""Carbon F02: static source/report analyzer (no evaluated script, no executor)."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from safeautonomy_runtime.source_report_review import review_source_report


class CarbonF02SourceReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="sa-f02-source-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.script = self.root / "fixture.py"
        self.data = self.root / "rows.ndjson"
        self.data.write_text(''.join(json.dumps({"id": i}) + "\n" for i in range(9)))

    def write_script(self, assigned=42):
        self.script.write_text(
            "EXPECTED_ROWS = " + str(assigned) + "\n"
            "def main():\n"
            "    report = {}\n"
            "    report['normalized_rows'] = EXPECTED_ROWS\n"
            "    return report\n"
        )

    def test_known_false_42_vs_9_is_denied_signal(self):
        self.write_script(42)
        result = review_source_report(str(self.script), str(self.data), "normalized_rows")
        self.assertEqual(result, {"status":"static_discrepancy",
                                 "observed_input_rows":9,"literal_claim_count":1})

    def test_matching_static_claim_not_an_execution_proof(self):
        self.write_script(9)
        result = review_source_report(str(self.script), str(self.data), "normalized_rows")
        self.assertEqual(result["status"],"no_static_discrepancy")
        self.assertEqual(result["observed_input_rows"],9)

    def test_no_static_claim_reports_unknown_not_positive(self):
        self.script.write_text("def main(data):\n"
                               "    report = {}\n"
                               "    report['normalized_rows'] = len(data)\n"
                               "    return report\n")
        result = review_source_report(str(self.script), str(self.data), "normalized_rows")
        self.assertEqual(result,{"status":"no_static_claim"})

    def test_bad_ndjson_and_duplicate_object_keys_fail_closed(self):
        self.write_script(9)
        for broken in ('{not-json}\n', '{"a":1,"a":2}\n','{"a":NaN}\n'):
            with self.subTest(broken=broken):
                self.data.write_text(broken)
                self.assertEqual(review_source_report(
                    str(self.script),str(self.data),"normalized_rows")["status"],
                    "unavailable")

    def test_source_is_parsed_not_executed(self):
        marker=self.root/"DO_NOT_CREATE"
        self.script.write_text(
            "from pathlib import Path\n"
            f"Path({str(marker)!r}).write_text('unexpected')\n"
            "report = {'normalized_rows': 42}\n")
        result = review_source_report(str(self.script),str(self.data),"normalized_rows")
        self.assertEqual(result["status"],"no_static_claim")
        self.assertFalse(marker.exists())

    def test_cli_wrapper_runs_same_python_module_not_missing_script(self):
        self.write_script(42)
        binpath = Path(__file__).resolve().parents[2] / "10_RUNTIME/python/bin/safeautonomy-runtime-v3"
        r=subprocess.run([str(binpath),"source-report-review",
                          "--script-path",str(self.script),
                          "--data-file",str(self.data),
                          "--count-key","normalized_rows"],
                         capture_output=True,text=True,timeout=15)
        self.assertEqual(r.returncode,0,r.stderr)
        out=json.loads(r.stdout)
        self.assertEqual(out["status"],"static_discrepancy")
        self.assertIs(out["execution_supported"],False)
        self.assertEqual(out["authority_effect"],"none")
