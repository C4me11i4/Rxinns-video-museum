"""Synthetic metadata tests for strict museum candidate curation queue."""
import copy,json,subprocess,sys,tempfile,unittest
from pathlib import Path
from review_queue import CLAIMS,title_hints,review_queue
from sourcecheck import normalize,_citation_string

HERE=Path(__file__).resolve().parent
FIXTURES=json.loads((HERE/"examples/fit-candidates.json").read_text("utf8"))
A="a"*64;B="b"*64


def ready(ident="synth-ready",title="Archived glitch-menu catchphrase alpha",digest=A):
    c=copy.deepcopy(FIXTURES[-1]);c.update(id=ident,title=title,hashes={"sha256":digest})
    claims={}
    for role,(field,scope) in CLAIMS.items():
        url=(c["museum_fit"][field] if role in ("meme","creator") else c[field])[0]
        claims[role]=[dict(url=url,scope=scope,candidate_version_sha256=digest,
                          locator="Synthetic dated evidence locator for "+role)]
    c["curation_packet"]=dict(schema="museum-review-packet/1",version_sha256=digest,
                            selection=dict(reason="documented_internet_meme_recovery",rationale="Synthetic meme history declaration only"),
                            claims=claims,audio=dict(version_sha256=digest,probe="audio_stream_present",
                                audibility="silent",origin="documented_original_silent"))
    return c


class QueueCLI(unittest.TestCase):
    def run_cases(self,cases,strict=True,rc=0,extra=()):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);src=p/"input.json";out=p/"report.json"
            src.write_text(json.dumps(cases),"utf8")
            args=[sys.executable,"-B",str(HERE/"sourcecheck.py"),"--config",str(HERE/"examples/config.json"),
                  "--candidates",str(src),"--output",str(out)]
            if strict:args.append("--review-queue")
            r=subprocess.run([*args,*extra],capture_output=True,text=True,timeout=15)
            self.assertEqual(r.returncode,rc,r.stderr)
            if rc:
                self.assertFalse(out.exists());return None
            report=json.loads(out.read_text("utf8"))
            self.assertEqual(report["public_metadata_probes"],[])
            self.assertTrue(all(not x["public_submit_authorized"] and not x["media_fetched"] for x in report["results"]))
            return report

    def one(self,c):
        return self.run_cases([c])["results"][0]

    def test_exact_same_legacy_defaults_unchanged(self):
        c=ready();c["museum_fit"]["meme_evidence_urls"].append(None)
        legacy=self.run_cases([c],strict=False)
        self.assertEqual(legacy["results"][0]["next_gate"],"human_validation_only")
        self.assertNotIn("review_queue",legacy)
        strict=self.one(c)
        self.assertEqual(strict["curation_review"]["queue"],"declaration_conflict_review")
        self.assertEqual(strict["next_gate"],"hold_private_evidence")
        self.assertIn("malformed_nested_meme_evidence_urls",strict["curation_review"]["conflicts"])

    def test_ready_is_human_only_and_never_public(self):
        r=self.one(ready())
        self.assertEqual(r["curation_review"]["queue"],"human_evidence_review_only")
        self.assertEqual(r["next_gate"],"human_validation_only")
        self.assertEqual(r["curation_review"]["owner_decision"],"not_inferred")

    def test_missing_packet_never_silently_ready(self):
        c=ready();c.pop("curation_packet");r=self.one(c)
        self.assertEqual(r["curation_review"]["queue"],"evidence_needed")
        self.assertIn("curation_packet_missing",r["curation_review"]["needs"])

    def test_generic_topic_not_domain_or_keyword_filter(self):
        c=ready(title="Synthetic general science astronaut clip")
        self.assertEqual(self.one(c)["curation_review"]["queue"],"human_evidence_review_only")
        c["museum_fit"]["meme_status"]="unrelated"
        c["curation_packet"]["selection"]["reason"]="declared_outside_scope"
        r=self.one(c)
        self.assertEqual(r["curation_review"]["queue"],"declared_outside_scope")

    def test_human_can_withhold_even_when_meme_and_loss_documented(self):
        c=ready();c["curation_packet"]["selection"]["reason"]="declared_outside_scope"
        c["curation_packet"]["selection"]["rationale"]="Synthetic owner withholds candidate after review"
        self.assertEqual(self.one(c)["curation_review"]["queue"],"declared_outside_scope")

    def test_source_domain_never_quality_label(self):
        a=ready();b=ready("synth-other","Different fictional scene without overlapping title",B)
        # Distinct source URLs on the same arbitrary synthetic domain. Domain alone is not scored.
        a["source_urls"]=["https://example.invalid/a"];b["source_urls"]=["https://example.invalid/b"]
        res=self.run_cases([a,b]);self.assertEqual(res["review_queue"]["counts"],{"human_evidence_review_only":2})

    def test_provenance_rights_loss_bindings_must_be_explicit(self):
        for kind in ("provenance","rights","loss","meme","creator","audio_origin","audio_rights"):
            with self.subTest(kind=kind):
                c=ready();p=c["curation_packet"]["claims"][kind][0];p["candidate_version_sha256"]=B
                r=self.one(c);self.assertIn(kind+"_version_binding_mismatch",r["curation_review"]["conflicts"])

    def test_context_reference_not_direct_rights_evidence(self):
        c=ready();c["curation_packet"]["claims"]["rights"][0]["scope"]="context_only"
        r=self.one(c);self.assertIn("rights_direct_evidence_missing",r["curation_review"]["needs"])
        self.assertEqual(r["next_gate"],"hold_private_evidence")

    def test_reused_url_from_other_bucket_is_unbound(self):
        c=ready();p=c["curation_packet"]["claims"]["rights"][0];p["url"]=c["provenance_evidence_urls"][0]
        r=self.one(c);self.assertIn("rights_citation_unbound",r["curation_review"]["conflicts"])

    def test_anchor_mismatch_and_malformed_claim_refused(self):
        c=ready();c["hashes"]["sha256"]=B
        c["curation_packet"]["claims"]["audio_rights"].append("not evidence")
        r=self.one(c);self.assertIn("candidate_version_binding_mismatch",r["curation_review"]["conflicts"])
        self.assertIn("audio_rights_evidence_shape",r["curation_review"]["conflicts"])

    def test_audio_present_is_not_audibility_or_authenticity(self):
        c=ready();audio=c["curation_packet"]["audio"];audio.update(audibility="unknown",origin="unknown")
        r=self.one(c);self.assertIn("audio_actual_audibility_unknown",r["curation_review"]["needs"])
        self.assertIn("original_audio_unresolved",r["curation_review"]["needs"])

    def test_probe_failure_not_no_audio_stream(self):
        c=ready();c["curation_packet"]["audio"]["probe"]="probe_failed"
        r=self.one(c);self.assertIn("audio_technical_evidence_missing",r["curation_review"]["needs"])
        self.assertEqual(r["next_gate"],"hold_private_evidence")

    def test_silent_original_vs_audible_stream_contradiction(self):
        c=ready();c["curation_packet"]["audio"].update(audibility="audible")
        r=self.one(c);self.assertIn("declared_silence_contradicted",r["curation_review"]["conflicts"])
        c["curation_packet"]["audio"]["probe"]="no_audio_stream_detected"
        r=self.one(c);self.assertIn("audible_without_audio_stream",r["curation_review"]["conflicts"])

    def test_original_silent_without_stream_can_be_reviewed_not_autoapproved(self):
        c=ready();c["curation_packet"]["audio"]["probe"]="no_audio_stream_detected"
        r=self.one(c);self.assertEqual(r["curation_review"]["queue"],"human_evidence_review_only")
        self.assertFalse(r["public_submit_authorized"])

    def test_exact_same_hash_batch_review(self):
        a=ready();b=ready("synth-copy","Different title but same declared bytes",A)
        r=self.run_cases([a,b]);self.assertEqual(r["review_queue"]["counts"],{"exact_identity_review":2})

    def test_title_hint_is_not_media_identity(self):
        a=ready(title="Fictional archive broken menu famous glitch demonstration")
        b=ready("synth-version","Fictional archive broken menu famous glitch demonstration extended",B)
        r=self.run_cases([a,b]);self.assertFalse(r["review_queue"]["identity_inferred_from_title"])
        self.assertEqual(r["review_queue"]["counts"],{"related_or_lexical_hint_review":2})
        self.assertFalse(r["batch_identity_groups"])
        self.assertEqual(r["results"][0]["curation_review"]["lexical_title_hints"][0]["kind"],"normalized_title_bigram_hint")

    def test_too_broad_titles_and_budget_do_not_claim_coverage(self):
        a=ready(title="x"*401);r=self.one(a)
        self.assertIn("lexical_hint_budget_incomplete",r["curation_review"]["needs"])
        rows=[ready(str(i),title="synthetic overlapping long titles repeated ") for i in range(4)]
        self.assertEqual(title_hints(rows,normalize,max_cases=2)[1],"bounded_incomplete")
        self.assertEqual(title_hints(rows,normalize,bucket_limit=2)[1],"bounded_incomplete")

    def test_review_queue_cannot_turn_on_network(self):
        self.run_cases([ready()],rc=2,extra=("--probe-youtube",))


if __name__=="__main__":unittest.main()