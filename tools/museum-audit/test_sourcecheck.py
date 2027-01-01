import json
from pathlib import Path
import tempfile
import unittest
import sourcecheck as s
from unittest.mock import patch

class SourceCheck(unittest.TestCase):
    def test_youtube_share_and_watch_same_id(self):
        self.assertEqual(s.url_keys("https://youtu.be/AbcDEf12_-3?si=a"),s.url_keys("https://www.youtube.com/watch?v=AbcDEf12_-3&t=2"))
    def test_youtube_id_case_preserved(self):
        self.assertNotEqual(s.url_keys("https://youtu.be/AbcDEf12_-3"),s.url_keys("https://youtu.be/abcDEf12_-3"))
    def test_youtube_shorts(self):
        self.assertEqual(s.url_keys("https://youtube.com/shorts/AbcDEf12_-3"),[("media_id","youtube:AbcDEf12_-3")])
    def test_nico(self):
        self.assertEqual(s.url_keys("https://nico.ms/sm99999999999"),s.url_keys("https://www.nicovideo.jp/watch/sm99999999999?from=33"))
    def test_vimeo(self):
        self.assertEqual(s.url_keys("https://vimeo.com/123456"),s.url_keys("https://player.vimeo.com/video/123456"))
    def test_bili_parts_distinct(self):
        self.assertNotEqual(s.url_keys("https://www.bilibili.com/video/BV1xx?p=1"),s.url_keys("https://www.bilibili.com/video/BV1xx?p=2"))
    def test_generic_tracking_only(self):
        self.assertEqual(s.url_keys("https://www.example.org/a?q=1&si=x"),s.url_keys("https://example.org/a?q=1"))
        self.assertNotEqual(s.url_keys("https://example.org/a?q=1"),s.url_keys("https://example.org/a?q=2"))
    def test_archive_item_not_same_media(self):
        self.assertEqual(s.url_keys("https://archive.org/details/x"),[("archive_collection","ia:x")])
        self.assertEqual(s.url_keys("https://archive.org/download/x/a%20b.webm"),
                         [("archive_collection","ia:x"),("media_id","ia-file:x/a b.webm")])
    def test_url_extraction(self):
        self.assertEqual(list(s.urls("出处 https://youtu.be/AbcDEf12_-3，及 https://example.org/a. ")),
                         ["https://youtu.be/AbcDEf12_-3","https://example.org/a"])
    def test_url_apostrophe_balanced_parens(self):
        self.assertEqual(list(s.urls("出处 [电影](https://example.org/L'uomo_(1921)).")),
                        ["https://example.org/L'uomo_(1921)"])
        self.assertEqual(s.url_keys("https://example.org/L'uomo_(1921)"),
                         s.url_keys("https://example.org/L%27uomo_%281921%29"))
    def test_reject_credentials_domain_trick(self):
        self.assertEqual(s.url_keys("https://user:pw@example.org/a"),[])
        self.assertFalse(any(t=="media_id" for t,k in s.url_keys("https://youtube.com.evil.example/watch?v=AbcDEf12_-3")))
    def test_normalize_cjk_latin(self):
        self.assertEqual(s.normalize("ＮＮＮ臨時放送～"),s.normalize("NNN臨時放送"))
    def test_hash_algorithm_separation(self):
        idx=s.Index(); h="a"*40
        idx.add_row("tree","1","Old video",hashes={"git_blob_sha1":h})
        self.assertEqual(idx.check({"id":"a","title":"New unrelated video","hashes":{"raw_sha1":h}})["duplicate_triage"],"no_metadata_match")
        self.assertEqual(idx.check({"id":"b","title":"New unrelated video","hashes":{"git_blob_sha1":h}})["duplicate_triage"],"same_identity_review")
    def test_context_url_not_hard_duplicate(self):
        idx=s.Index()
        idx.add_row("note","1","different",refs=["link https://youtu.be/AbcDEf12_-3"])
        r=idx.check({"id":"1","title":"candidate","source_urls":["https://youtube.com/watch?v=AbcDEf12_-3"]})
        self.assertEqual(r["duplicate_triage"],"context_only_review")
        self.assertFalse(r["public_submit_authorized"])
    def test_same_archive_different_file(self):
        idx=s.Index()
        idx.add_row("x","1","different",srcs=["https://archive.org/download/item/a.mp4"])
        r=idx.check({"id":"1","title":"candidate","source_urls":["https://archive.org/download/item/b.mp4"]})
        self.assertEqual(r["duplicate_triage"],"context_only_review")
        self.assertEqual(r["potential_matches"][0]["reasons"],["archive_collection"])
    def test_gate_never_publishes(self):
        candidate={"id":"1","title":"candidate","rights_status":"exact_version_verified","audio_rights_status":"documented_silent",
                   "loss_status":"documented","provenance_status":"documented"}
        idx=s.Index()
        self.assertEqual(idx.check(candidate)["next_gate"],"hold_private_evidence")
        self.assertIn("rights_evidence_urls",idx.check(candidate)["missing_evidence_url_fields"])
        for k in ("source_urls","rights_evidence_urls","loss_evidence_urls","provenance_evidence_urls","audio_evidence_urls"):
            candidate[k]=["https://example.invalid/synthetic-test/"+k]
        self.assertEqual(idx.check(candidate)["next_gate"],"hold_private_evidence")
        candidate["museum_fit"]={"meme_status":"documented","creator_original":"documented_unavailable",
            "meme_evidence_urls":["https://example.invalid/meme"],
            "creator_evidence_urls":["https://example.invalid/creator-history"]}
        self.assertEqual(idx.check(candidate)["next_gate"],"hold_private_evidence")
        fixtures=json.loads((Path(__file__).parent/"examples/config.json").read_text("utf-8"))
        idx.snapshot=s.snapshot_coverage(fixtures["as_of"],[dict(r,records=r["coverage"]["indexed_rows"]) for r in fixtures["inputs"]])
        self.assertEqual(idx.check(candidate)["next_gate"],"human_validation_only")
        self.assertFalse(idx.check(candidate)["public_submit_authorized"])
        candidate["audio_rights_status"]="unknown"
        self.assertEqual(idx.check(candidate)["next_gate"],"hold_private_evidence")
    def test_output_overwrite_refused(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"report.json";p.write_text("sentinel")
            with self.assertRaises(SystemExit):
                s.main(["--config","does-not-exist","--candidates","does-not-exist","--output",str(p)])
            self.assertEqual(p.read_text(),"sentinel")
    def test_no_arbitrary_network(self):
        with patch("sourcecheck.build_opener") as op:
            self.assertIsNone(s.probe_youtube("https://not-youtube.example/watch?v=AbcDEf12_-3"))
            op.assert_not_called()
    def test_platform_unavailable_not_loss(self):
        from urllib.error import HTTPError
        with patch("sourcecheck.build_opener") as op:
            op.return_value.open.side_effect=HTTPError("https://www.youtube.com/oembed",403,"Forbidden",{},None)
            r=s.probe_youtube("https://youtu.be/AbcDEf12_-3")
            self.assertEqual(r["http"],403)
            self.assertIn("not proof of deletion",r["meaning"])
            self.assertFalse(r["media_fetched"])
    def test_synthetic_cli_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            (p/"index.csv").write_text("title,来源页\nSynthetic title,https://example.invalid/item/a\n",encoding="utf-8")
            (p/"config.json").write_text(json.dumps({"inputs":[{"kind":"csv","path":"index.csv","label":"synthetic"}]}),encoding="utf-8")
            (p/"candidates.json").write_text(json.dumps([{"id":"same","title":"Synthetic title","source_urls":["https://example.invalid/item/a"]},{"id":"other","title":"Unrelated test"}]),encoding="utf-8")
            with patch("sourcecheck.build_opener") as op:
                s.main(["--config",str(p/"config.json"),"--candidates",str(p/"candidates.json"),"--output",str(p/"report.json")])
                op.assert_not_called()
            j=json.loads((p/"report.json").read_text(encoding="utf-8"))
            self.assertEqual(j["indexed_records"],1)
            self.assertEqual([r["duplicate_triage"] for r in j["results"]],["likely_related_review","no_metadata_match"])
            self.assertTrue(all(not r["public_submit_authorized"] and not r["media_fetched"] for r in j["results"]))
if __name__=="__main__": unittest.main(verbosity=2)
