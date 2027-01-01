"""Synthetic metadata only: review same media across candidates in this batch."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from sourcecheck import batch_identity_review

HERE=Path(__file__).resolve().parent
A="https://youtu.be/AbcDEf12_-3"
B="https://www.youtube.com/watch?v=AbcDEf12_-3"
C="https://youtu.be/abcDEf12_-3"

def row(i,urls=(),**extra):
    return {"id":i,"title":"same fictional name","source_urls":list(urls),**extra}

class BatchTests(unittest.TestCase):
    def test_distinct_links_same_platform_item(self):
        g,r=batch_identity_review([row("a",[A]),row("b",[B])])
        self.assertEqual(g[0]["candidate_ids"],["a","b"]); self.assertEqual(g[0]["reasons"],["platform_media_id"])
        self.assertEqual(r,[["batch-0001"],["batch-0001"]])

    def test_same_hashes_are_case_normalised_within_algorithm(self):
        g,_=batch_identity_review([row("a",hashes={"sha256":"A"*64}),row("b",hashes={"sha256":"a"*64})])
        self.assertEqual(g[0]["reasons"],["hash:sha256"])

    def test_distinct_hash_namespaces_remain_independent(self):
        g,_=batch_identity_review([row("a",hashes={"git_blob_sha1":"a"*40}),row("b",hashes={"raw_sha1":"a"*40})])
        self.assertEqual(g,[])

    def test_hash_and_id_support_same_group_once(self):
        h={"sha256":"a"*64}
        g,r=batch_identity_review([row("a",[A,A,B],hashes=h),row("b",[B],hashes=h)])
        self.assertEqual(len(g),1); self.assertEqual(len(r[0]),1)
        self.assertEqual(set(g[0]["reasons"]),{"hash:sha256","platform_media_id"})

    def test_titles_generic_links_and_collection_never_hard_group(self):
        urls=["https://example.invalid/shared-folder","https://archive.org/details/fictional-collection"]
        g,_=batch_identity_review([row("a",urls),row("b",urls)])
        self.assertEqual(g,[])

    def test_reference_not_identity(self):
        self.assertEqual(batch_identity_review([row("a",[A]),row("b",reference_urls=[B])])[0],[])

    def test_preserve_id_case_bili_part(self):
        urls=[A,C,"https://www.bilibili.com/video/BV1xx?p=1","https://www.bilibili.com/video/BV1xx?p=2"]
        self.assertEqual(batch_identity_review([row(i,[u]) for i,u in enumerate(urls)])[0],[])

    def test_repeating_a_link_within_one_item_is_not_batch_evidence(self):
        self.assertEqual(batch_identity_review([row(1,[A,A,B])])[0],[])

    def test_no_transitive_merge(self):
        h={"sha256":"f"*64}
        g,_=batch_identity_review([row("a",[A]),row("b",[B],hashes=h),row("c",hashes=h)])
        self.assertEqual({tuple(x["candidate_ids"]) for x in g},{("a","b"),("b","c")})

    def test_hundred_row_common_source_stays_one_group(self):
        g,r=batch_identity_review([row(str(i),[A]) for i in range(100)])
        self.assertEqual(len(g),1); self.assertEqual(len(g[0]["candidate_ids"]),100)
        self.assertEqual(sum(map(len,r)),100)
        self.assertNotIn("youtu",json.dumps(g))

    def test_cli_forces_hold_even_if_historical_index_has_no_match(self):
        base=json.loads((HERE/"examples/fit-candidates.json").read_text("utf-8"))[2]
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); inp=root/"candidates.json"; out=root/"report.json"
            inp.write_text(json.dumps([dict(copy.deepcopy(base),id=i,title=i,source_urls=[u]) for i,u in [("alpha",A),("beta",B),("gamma",C)]]),"utf-8")
            proc=subprocess.run([sys.executable,str(HERE/"sourcecheck.py"),"--config",str(HERE/"examples/config.json"),"--candidates",str(inp),"--output",str(out)],capture_output=True,text=True)
            self.assertEqual(proc.returncode,0,proc.stderr)
            doc=json.loads(out.read_text("utf-8"))
            self.assertEqual([r["duplicate_triage"] for r in doc["results"]],["no_metadata_match"]*3)
            self.assertEqual([r["next_gate"] for r in doc["results"]],["hold_private_evidence","hold_private_evidence","human_validation_only"])
            self.assertEqual(doc["batch_identity_groups"][0]["candidate_ids"],["alpha","beta"])
            self.assertTrue(all(not r["public_submit_authorized"] and not r["media_fetched"] for r in doc["results"]))

if __name__=="__main__":
    unittest.main()
