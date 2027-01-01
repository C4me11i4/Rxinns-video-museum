"""Evidence schema faults stay private and do not poison independent rows."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import sourcecheck as sc

HERE=Path(__file__).resolve().parent
BASE=json.loads((HERE/"examples/fit-candidates.json").read_text("utf-8"))[-1]
CFG=json.loads((HERE/"examples/config.json").read_text("utf-8"))
def fresh():
    idx=sc.Index()
    idx.snapshot=sc.snapshot_coverage(CFG["as_of"],[dict(x,records=x["coverage"]["indexed_rows"]) for x in CFG["inputs"]])
    return idx

class CandidateSchemaTests(unittest.TestCase):
    def test_dictionaries_are_not_evidence_urls(self):
        c=dict(BASE,rights_evidence_urls={"https://example.invalid/fabricated-rights":False})
        r=fresh().check(c)
        self.assertEqual(r["next_gate"],"hold_private_evidence")
        self.assertIn("rights_evidence_urls:expected_list",r["input_errors"])
        self.assertIn("rights_evidence_urls",r["missing_evidence_url_fields"])

    def test_bad_url_field_shapes_do_not_crash(self):
        for key in sc.EVIDENCE_URL_FIELDS + sc.OPTIONAL_URL_FIELDS:
            for value in (None,{},1,True,"https://example.invalid/untyped-string"):
                c=dict(BASE,**{key:value})
                r=fresh().check(c)
                self.assertEqual(r["next_gate"],"hold_private_evidence")
                self.assertIn(key+":expected_list",r["input_errors"])

    def test_mixed_invalid_urls_are_reported_without_suppressing_valid_hints(self):
        idx=fresh()
        url="https://youtu.be/AbcDEf12_-3"
        idx.add_row("synthetic",1,"A historical record",srcs=[url])
        r=idx.check(dict(BASE,source_urls=[url,None,["nested"]]))
        self.assertEqual(r["duplicate_triage"],"same_identity_review")
        self.assertIn("source_urls:invalid_item",r["input_errors"])
        self.assertEqual(r["next_gate"],"hold_private_evidence")

    def test_bad_url_strings_are_not_citations(self):
        for value in ("file:///private/video", "data:text/plain,evidence", "https://u:p@example.invalid/x",
                      "https://example.invalid/x trailing text","https://ex\nample.invalid/a",""):
            r=fresh().check(dict(BASE,source_urls=[value]))
            self.assertIn("source_urls:invalid_item",r["input_errors"])
            self.assertEqual(r["next_gate"],"hold_private_evidence")

    def test_hash_malformed_object_and_wrong_algorithm_or_length(self):
        for value,reason in [(None,"expected_object"),([], "expected_object"),({"sha256":"abc"}, "invalid_algorithm_or_digest"),({"MD5":"a"*32},"invalid_algorithm_or_digest"),({"sha256":1},"invalid_algorithm_or_digest")]:
            r=fresh().check(dict(BASE,hashes=value))
            self.assertIn("hashes:"+reason,r["input_errors"])
            self.assertEqual(r["next_gate"],"hold_private_evidence")

    def test_non_string_status_fields_cannot_become_status(self):
        for field in sc.STATUS_FIELDS:
            for value in [True,{},["exact_version_verified"],None]:
                r=fresh().check(dict(BASE,**{field:value}))
                self.assertIn(field+":expected_string",r["input_errors"])
                self.assertEqual(r["next_gate"],"hold_private_evidence")

    def test_bad_alias_fields_do_not_create_character_matches(self):
        r=fresh().check(dict(BASE,aliases="not an array"))
        self.assertIn("aliases:expected_list",r["input_errors"])

    def test_unknown_id_shapes_or_duplicates_need_batch_correction(self):
        for cases in [None,{},
                      [None],
                      [dict(BASE,id=True)],[dict(BASE,id=[])],
                      [dict(BASE,title="  ")],
                      [BASE,dict(BASE)],[dict(BASE,id=42),dict(BASE,id="42")]]:
            with self.assertRaises(ValueError):
                sc.validate_identities(cases)

    def test_good_case_has_no_errors_and_is_still_not_an_approval(self):
        r=fresh().check(BASE)
        self.assertEqual(r["input_errors"],[])
        self.assertEqual(r["next_gate"],"human_validation_only")
        self.assertFalse(r["public_submit_authorized"])

    def test_real_cli_mixed_faulty_fields_and_valid_peer(self):
        with tempfile.TemporaryDirectory() as td:
            td=Path(td);candidates=td/"candidate.json";out=td/"result.json"
            rows=[dict(BASE,id="dict",rights_evidence_urls={"https://example.invalid/fabricated":False}),
                  dict(BASE,id="nulls",source_urls=None,hashes=None,audio_rights_status=None),
                  dict(BASE,id="valid")]
            candidates.write_text(json.dumps(rows),"utf-8")
            run=subprocess.run([sys.executable,str(HERE/"sourcecheck.py"),"--config",str(HERE/"examples/config.json"),"--candidates",str(candidates),"--output",str(out)],capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stderr)
            r=json.loads(out.read_text("utf-8"))
            self.assertEqual([x["next_gate"] for x in r["results"]],["hold_private_evidence","hold_private_evidence","human_validation_only"])
            self.assertEqual(r["next_gate_counts"],{"hold_private_evidence":2,"human_validation_only":1})
            self.assertIn("source_urls:expected_list",r["results"][1]["input_errors"])
            self.assertTrue(all(not x["public_submit_authorized"] and not x["media_fetched"] for x in r["results"]))
            self.assertEqual(r["public_metadata_probes"],[])

    def test_real_cli_invalid_ids_do_not_create_misleading_report(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);inp=root/"candidate.json";out=root/"result.json"
            inp.write_text(json.dumps([BASE,dict(BASE,id=[])]),"utf-8")
            r=subprocess.run([sys.executable,str(HERE/"sourcecheck.py"),"--config",str(HERE/"examples/config.json"),"--candidates",str(inp),"--output",str(out)],capture_output=True,text=True)
            self.assertNotEqual(r.returncode,0)
            self.assertIn("row 2: missing valid id/title",r.stderr)
            self.assertFalse(out.exists())

if __name__=="__main__":
    unittest.main()
