"""Synthetic, metadata-only tests for repo-specific editorial fit."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import sourcecheck as sc

HERE = Path(__file__).resolve().parent
CASES = json.loads((HERE / "examples/fit-candidates.json").read_text(encoding="utf-8"))
class FitTests(unittest.TestCase):
    def complete_index(self):
        idx=sc.Index()
        cfg=json.loads((HERE/"examples/config.json").read_text("utf-8"))
        idx.snapshot=sc.snapshot_coverage(cfg["as_of"],[dict(row,records=row["coverage"]["indexed_rows"]) for row in cfg["inputs"]])
        return idx

    def candidate(self):
        return copy.deepcopy(CASES[2])

    def test_museum_fit_is_not_from_title(self):
        c=self.candidate(); c["title"]="NASA Internet Lost Media Viral Video"; c.pop("museum_fit")
        self.assertEqual(self.complete_index().check(c)["next_gate"], "hold_private_evidence")

    def test_explicit_nonmeme_blocks_even_with_rights(self):
        r=self.complete_index().check(CASES[0])
        self.assertEqual(r["next_gate"],"hold_private_evidence")
        self.assertIn("not_an_internet_meme",r["museum_fit"]["reasons"])

    def test_creator_original_available_blocks_even_if_loss_claimed(self):
        r=self.complete_index().check(CASES[1])
        self.assertEqual(r["next_gate"],"hold_private_evidence")
        self.assertIn("creator_original_available",r["museum_fit"]["reasons"])

    def test_original_liveness_cannot_be_inferred_from_mirror_or_404(self):
        for status in ("only_mirror_found","returned_404","unknown",""):
            with self.subTest(status=status):
                c=self.candidate(); c["museum_fit"]["creator_original"]=status
                self.assertEqual(self.complete_index().check(c)["museum_fit"]["status"],"insufficient_fit_evidence")

    def test_missing_or_malformed_evidence_holds(self):
        for k in ("meme_evidence_urls","creator_evidence_urls"):
            for bad in (None,[],[["https://example.invalid/x"]],"https://example.invalid/x",[None],["local"],["https://u:p@example.invalid/a"]):
                with self.subTest(field=k, data=bad):
                    c=self.candidate(); c["museum_fit"][k]=bad
                    self.assertIn(k+"_missing",self.complete_index().check(c)["museum_fit"]["reasons"])

    def test_malformed_declarations_fail_closed(self):
        for f in (None,True,[],42,"documented",{"meme_status":["documented"],"creator_original":{"a":1}}):
            with self.subTest(f=f):
                c=self.candidate(); c["museum_fit"]=f
                self.assertEqual(self.complete_index().check(c)["next_gate"],"hold_private_evidence")

    def test_complete_claims_never_approve(self):
        r=self.complete_index().check(self.candidate())
        self.assertEqual(r["next_gate"],"human_validation_only")
        self.assertFalse(r["public_submit_authorized"])
        self.assertFalse(r["museum_fit"]["owner_acceptance_inferred"])

    def test_audio_missing_still_holds(self):
        c=self.candidate(); c["audio_rights_status"]="no_stream"
        self.assertEqual(self.complete_index().check(c)["next_gate"],"hold_private_evidence")

    def test_real_duplicates_cant_bypass_with_fit_evidence(self):
        c=self.candidate(); idx=self.complete_index(); idx.add_row("synthetic",1,c["title"])
        self.assertEqual(idx.check(c)["next_gate"],"hold_private_evidence")

    def test_not_a_topic_blacklist(self):
        c=self.candidate(); c["title"]="Fictional space agency calibration video meme"
        self.assertEqual(self.complete_index().check(c)["next_gate"],"human_validation_only")

    def test_real_cli_three_distinct_cases(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/"report.json"
            p=subprocess.run([sys.executable,str(HERE/"sourcecheck.py"),"--config",str(HERE/"examples/config.json"),"--candidates",str(HERE/"examples/fit-candidates.json"),"--output",str(out)],capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr)
            doc=json.loads(out.read_text("utf-8"))
            self.assertEqual(doc["public_metadata_probes"],[])
            self.assertEqual([r["next_gate"] for r in doc["results"]],["hold_private_evidence","hold_private_evidence","human_validation_only"])
            self.assertTrue(all(r["public_submit_authorized"] is False and r["media_fetched"] is False for r in doc["results"]))

if __name__=="__main__":
    unittest.main()
