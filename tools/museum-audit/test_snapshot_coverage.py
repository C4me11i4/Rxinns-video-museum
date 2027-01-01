"""No external contact, no media. Exercise missing snapshot failure modes."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import sourcecheck as sc

HERE=Path(__file__).resolve().parent
DATE="2026-12-30"
CFG=json.loads((HERE/"examples/config.json").read_text("utf-8"))
def sources():
    return [dict(copy.deepcopy(x),records=x["coverage"]["indexed_rows"]) for x in CFG["inputs"]]

class SnapshotTests(unittest.TestCase):
    def test_empty_index_cannot_advance(self):
        case=json.loads((HERE/"examples/fit-candidates.json").read_text("utf-8"))[2]
        self.assertEqual(sc.Index().check(case)["next_gate"],"hold_private_evidence")

    def test_requires_both_snapshot_scopes(self):
        for src in sources():
            r=sc.snapshot_coverage(DATE,[src])
            self.assertEqual(r["status"],"insufficient_snapshot_coverage")
            self.assertTrue(any(x.startswith("missing_covered_scope:") for x in r["coverage_reasons"]))

    def test_row_count_cannot_be_claimed_incorrectly(self):
        for n in [True,False,-1,2,"1",None]:
            items=sources(); items[0]["coverage"]["indexed_rows"]=n
            self.assertIn("input_0:indexed_row_count_mismatch",sc.snapshot_coverage(DATE,items)["coverage_reasons"])

    def test_unconfirmed_pages_hold(self):
        for flag in [False,"true",1,None]:
            items=sources(); items[1]["coverage"]["complete"]=flag
            self.assertIn("input_1:pagination_unconfirmed",sc.snapshot_coverage(DATE,items)["coverage_reasons"])

    def test_undated_legacy_inputs_cant_claim_complete(self):
        items=sources()
        for r in items: r.pop("coverage")
        self.assertIn("comparison_date_missing_or_invalid",sc.snapshot_coverage(None,items)["coverage_reasons"])

    def test_comparison_date_matches_each_snapshot(self):
        items=sources(); items[0]["coverage"]["captured_on"]="2026-12-29"
        self.assertIn("input_0:not_same_declared_date",sc.snapshot_coverage(DATE,items)["coverage_reasons"])
        for day in ("date",None,"2026-13-05","2026-1-2",True):
            self.assertEqual(sc.snapshot_coverage(day,sources())["status"],"insufficient_snapshot_coverage")

    def test_truncated_tree_cannot_be_certified_complete(self):
        items=sources(); items[0]["kind"]="tree"
        for flag in [True,None,"false",0]:
            items[0]["truncated"]=flag
            self.assertIn("input_0:tree_incomplete_or_unknown",sc.snapshot_coverage(DATE,items)["coverage_reasons"])

    def test_pr_index_is_not_a_pr_files_snapshot(self):
        items=sources(); items[1]["kind"]="pr_index"
        self.assertIn("input_1:scope_kind_mismatch",sc.snapshot_coverage(DATE,items)["coverage_reasons"])

    def test_malformed_scope_holds(self):
        for val in ({}, "done", {"scope":[]},{"scope":"unknown"}):
            items=sources(); items[0]["coverage"]=val
            self.assertEqual(sc.snapshot_coverage(DATE,items)["status"],"insufficient_snapshot_coverage")

    def test_ancillary_truncated_input_not_ignored(self):
        items=sources()+[{"kind":"tree","truncated":True,"records":100}]
        self.assertIn("input_2:tree_incomplete_or_unknown",sc.snapshot_coverage(DATE,items)["coverage_reasons"])

    def test_complete_synthetic_snapshot_still_not_live_proof(self):
        r=sc.snapshot_coverage(DATE,sources())
        self.assertEqual(r["status"],"claims_for_declared_date_only")
        self.assertFalse(r["live_repository_checked"]); self.assertEqual(r["as_of"],DATE)

    def test_absent_tree_is_not_an_empty_tree(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"bad.json"; path.write_text('{"truncated":false}',"utf-8")
            with self.assertRaisesRegex(ValueError,"missing its file list"):
                sc.Index().load_tree(path,"synthetic")

    def test_pr_error_body_is_not_a_complete_empty_file_list(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"bad.json"
            for bad in ({}, {"message":"not found"}, [{"number":100}], [{"filename":""}]):
                path.write_text(json.dumps(bad),"utf-8")
                with self.assertRaisesRegex(ValueError,"named files"):
                    sc.Index().load_pr(path,"synthetic")

    def test_real_cli_truncated_and_stale_tree_faults(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); cfg=copy.deepcopy(CFG)
            cfg["inputs"][0].update(kind="tree",path="tree.json");cfg["inputs"][0]["coverage"]["indexed_rows"]=0
            cfg["inputs"][1]["path"]=str(HERE/"examples/contribution-files.json")
            cfg["inputs"][1]["coverage"]["captured_on"]="2026-12-29"
            (root/"config.json").write_text(json.dumps(cfg),"utf-8")
            (root/"tree.json").write_text(json.dumps({"tree":[],"truncated":True}),"utf-8")
            out=root/"report.json"
            p=subprocess.run([sys.executable,str(HERE/"sourcecheck.py"),"--config",str(root/"config.json"),"--candidates",str(HERE/"examples/fit-candidates.json"),"--output",str(out)],capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr)
            doc=json.loads(out.read_text("utf-8"))
            self.assertIn("input_0:tree_incomplete_or_unknown",doc["snapshot"]["coverage_reasons"])
            self.assertIn("input_1:not_same_declared_date",doc["snapshot"]["coverage_reasons"])
            self.assertTrue(all(r["next_gate"]=="hold_private_evidence" for r in doc["results"]))

if __name__=="__main__":
    unittest.main()
