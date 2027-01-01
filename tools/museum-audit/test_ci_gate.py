"""Synthetic tests of the review gate itself; no live repository or media reads."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import ci_gate as cg

class ReviewGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td) / "report.json"
            subprocess.run([sys.executable, str(cg.HERE/"sourcecheck.py"),
                            "--config",str(cg.HERE/"examples/config.json"),
                            "--candidates", str(cg.HERE/"examples/fit-candidates.json"),
                            "--output",str(p)],check=True,capture_output=True)
            cls.report=json.loads(p.read_text("utf-8"))

    def test_baseline_contract(self):
        cg.verify_report(self.report)

    def test_empty_report_fails(self):
        r=dict(self.report,results=[])
        with self.assertRaises(RuntimeError):
            cg.verify_report(r)

    def test_report_cannot_claim_publication(self):
        r=copy.deepcopy(self.report)
        r["results"][0]["public_submit_authorized"]=True
        with self.assertRaises(RuntimeError):
            cg.verify_report(r)

    def test_scope_regression_fails(self):
        r=copy.deepcopy(self.report)
        r["snapshot"]["live_repository_checked"]=True
        with self.assertRaises(RuntimeError):
            cg.verify_report(r)

    def test_external_probe_regression_fails(self):
        r=dict(self.report,public_metadata_probes=[{"synthetic":True}])
        with self.assertRaises(RuntimeError):
            cg.verify_report(r)

    def test_test_discovery_cannot_succeed_empty(self):
        with patch("ci_gate.unittest.defaultTestLoader.discover",
                   return_value=unittest.TestSuite()):
            with self.assertRaisesRegex(RuntimeError,"Missing expected"):
                cg.run_tests()

    def test_wrong_commit_stops_before_other_git_checks(self):
        with patch("ci_gate.git_value",return_value="different") as git:
            with self.assertRaisesRegex(RuntimeError,"triggering commit"):
                cg.verify_ci_checkout(Path("."),"synthetic")
            git.assert_called_once()

    def test_unsparse_checkout_stops_before_test_or_probe(self):
        with patch("ci_gate.git_value",side_effect=["synthetic","1","false"]):
            with self.assertRaisesRegex(RuntimeError,"Sparse checkout"):
                cg.verify_ci_checkout(Path("."),"synthetic")

if __name__ == "__main__":
    unittest.main()
