"""Optional museum curation queue. Declaration consistency only; no media/network calls."""
from collections import Counter, defaultdict
import re

SCHEMA = "museum-review-packet/1"
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
PACKET_FIELDS = {"schema","version_sha256","selection","claims","audio"}
CLAIMS = {
    "meme": ("meme_evidence_urls","meme_history"),
    "creator": ("creator_evidence_urls","original_history"),
    "loss": ("loss_evidence_urls","original_history"),
    "provenance": ("provenance_evidence_urls","exact_candidate"),
    "rights": ("rights_evidence_urls","exact_candidate"),
    "audio_origin": ("audio_evidence_urls","exact_candidate"),
    "audio_rights": ("audio_evidence_urls","exact_candidate"),
}
FIT_KEYS={"meme_status","creator_original","meme_evidence_urls","creator_evidence_urls"}


def nonempty(value,limit=600):
    return type(value) is str and bool(value.strip()) and len(value)<=limit and not any(ord(c)<32 for c in value)


def bounded_digest(v):
    return type(v) is str and DIGEST.fullmatch(v) is not None and v!="0"*64


def strict_refs(values,citation):
    return type(values) is list and bool(values) and len(values)<=100 and all(citation(v) for v in values)


def title_hints(cases,normalize,max_cases=1500,max_pairs=20000,bucket_limit=80):
    """Bounded lexical clues only. Never implies near-identical media."""
    refs=[[] for _ in cases]
    if len(cases)>max_cases:
        return refs,"bounded_incomplete"
    titles=[]; grams=[];index=defaultdict(list)
    for i,c in enumerate(cases):
        name=normalize(c.get("title",""))
        # Avoid very short/generic strings and unbounded work on absurd titles.
        if len(name)>400:return refs,"bounded_incomplete"
        titles.append(name)
        tokens={name[j:j+2] for j in range(len(name)-1)} if len(name)>=9 else set()
        grams.append(tokens)
        for g in tokens:index[g].append(i)
    pairs=set();limited=False
    for group in index.values():
        if len(group)>bucket_limit:
            limited=True;continue
        for x,i in enumerate(group):
            for j in group[x+1:]:
                pairs.add((min(i,j),max(i,j)))
                if len(pairs)>max_pairs:return refs,"bounded_incomplete"
    for i,j in sorted(pairs):
        if not grams[i] or not grams[j]:continue
        shared=len(grams[i]&grams[j]);union=len(grams[i]|grams[j])
        # String-level Jaccard only. Same-title ambiguity is included, not "same clip".
        if shared>=6 and shared*100>=union*72:
            score=round(shared/union,3)
            refs[i].append({"candidate_id":cases[j]["id"],"kind":"normalized_title_bigram_hint","score":score})
            refs[j].append({"candidate_id":cases[i]["id"],"kind":"normalized_title_bigram_hint","score":score})
    return refs,"bounded_incomplete" if limited else "bounded_lexical_only"


def packet_checks(case,result,citation):
    needed=[];conflicts=[]
    raw_fit=case.get("museum_fit")
    # Legacy parser retains valid entries of mixed nested arrays; opt-in rejects them.
    if type(raw_fit) is not dict:
        needed.append("fit_declaration_missing")
        fit={}
    else:
        fit=raw_fit
        if not set(fit)<=FIT_KEYS:conflicts.append("unexpected_fit_fields")
        for k in ("meme_evidence_urls","creator_evidence_urls"):
            if k in fit and not strict_refs(fit[k],citation):
                conflicts.append("malformed_nested_"+k)
    packet=case.get("curation_packet")
    if packet is None:
        needed.append("curation_packet_missing")
        return needed,conflicts
    if type(packet) is not dict or set(packet)!=PACKET_FIELDS or packet["schema"]!=SCHEMA:
        conflicts.append("curation_packet_schema")
        return needed,conflicts
    anchor=packet["version_sha256"]
    hashes=case.get("hashes")
    if not bounded_digest(anchor) or type(hashes) is not dict or hashes.get("sha256")!=anchor:
        conflicts.append("candidate_version_binding_mismatch")
    selection=packet["selection"]
    if type(selection) is not dict or set(selection)!={"reason","rationale"}:
        conflicts.append("selection_schema")
    else:
        reason=selection["reason"]
        if reason not in ("documented_internet_meme_recovery","declared_outside_scope","uncertain"):
            conflicts.append("selection_reason_unknown")
        elif reason!="documented_internet_meme_recovery":
            needed.append("selection_relevance_not_established")
        if reason=="documented_internet_meme_recovery" and fit.get("meme_status")=="unrelated":
            conflicts.append("selection_conflicts_with_fit")
        if not nonempty(selection["rationale"]):needed.append("selection_rationale_missing")
    claims=packet["claims"]
    if type(claims) is not dict or not set(claims)<=set(CLAIMS):
        conflicts.append("claim_schema")
        claims={}
    for role,(previous_field,scope) in CLAIMS.items():
        vals=claims.get(role)
        if vals is None or vals==[]:
            needed.append(role+"_evidence_missing")
            continue
        if type(vals) is not list or len(vals)>50:
            conflicts.append(role+"_evidence_shape")
            continue
        old=fit.get(previous_field) if role in ("meme","creator") else case.get(previous_field)
        old=old if type(old) is list else []
        direct=False
        for proof in vals:
            if type(proof) is not dict or set(proof)!={"url","scope","candidate_version_sha256","locator"}:
                conflicts.append(role+"_evidence_shape")
                continue
            if (not citation(proof["url"]) or proof["url"] not in old or
                    not nonempty(proof["locator"],300) or proof["scope"] not in (scope,"context_only")):
                conflicts.append(role+"_citation_unbound")
                continue
            if proof["candidate_version_sha256"]!=anchor:
                conflicts.append(role+"_version_binding_mismatch")
                continue
            if proof["scope"]==scope:direct=True
        if not direct:needed.append(role+"_direct_evidence_missing")
    audio=packet["audio"]
    audio_rights=case.get("audio_rights_status")
    if type(audio) is not dict or set(audio)!={"version_sha256","probe","audibility","origin"}:
        conflicts.append("audio_packet_schema")
    else:
        probe,audibility,origin=(audio[x] for x in ("probe","audibility","origin"))
        if (probe not in ("audio_stream_present","no_audio_stream_detected","probe_failed","not_examined","no_video_stream")
                or audibility not in ("audible","silent","unknown") or
                origin not in ("original","documented_original_silent","replacement","unknown")):
            conflicts.append("audio_declaration_unknown")
        if audio["version_sha256"]!=anchor:conflicts.append("audio_version_binding_mismatch")
        if probe in ("probe_failed","not_examined","no_video_stream"):needed.append("audio_technical_evidence_missing")
        if audibility=="unknown":needed.append("audio_actual_audibility_unknown")
        if origin in ("unknown","replacement"):needed.append("original_audio_unresolved")
        if probe=="no_audio_stream_detected" and audibility=="audible":
            conflicts.append("audible_without_audio_stream")
        if origin=="original":
            if audio_rights!="exact_version_verified":conflicts.append("original_audio_rights_conflict")
            if probe!="audio_stream_present" or audibility!="audible":
                needed.append("audible_original_not_observed")
        if origin=="documented_original_silent":
            if audio_rights!="documented_silent" or audibility=="audible":
                conflicts.append("original_silence_conflict")
            elif audibility!="silent":needed.append("original_silence_unconfirmed")
        if audio_rights=="documented_silent" and audibility=="audible":
            conflicts.append("declared_silence_contradicted")
    return sorted(set(needed)),sorted(set(conflicts))


def review_queue(cases,results,normalize,citation):
    if len(cases)!=len(results):
        raise ValueError("Queue inputs/results are not aligned")
    hints,near_status=title_hints(cases,normalize)
    tally=Counter()
    for i,(case,result) in enumerate(zip(cases,results)):
        if case["id"]!=result["id"]:raise ValueError("Queue case identity mismatch")
        needed,conflicts=packet_checks(case,result,citation)
        fit=result["museum_fit"]["status"]
        exact=(result["duplicate_triage"]=="same_identity_review" or bool(result.get("batch_identity_group_ids")))
        other_match=result["duplicate_triage"]!="no_metadata_match"
        if near_status=="bounded_incomplete":needed.append("lexical_hint_budget_incomplete")
        if conflicts or result["input_errors"]:
            queue="declaration_conflict_review"
        elif fit=="declared_outside_scope" or (
                isinstance(case.get("curation_packet"),dict) and
                isinstance(case["curation_packet"].get("selection"),dict) and
                case["curation_packet"]["selection"].get("reason")=="declared_outside_scope" and
                nonempty(case["curation_packet"]["selection"].get("rationale"))):
            queue="declared_outside_scope"
        elif exact:
            queue="exact_identity_review"
        elif needed:
            queue="evidence_needed"
        elif other_match or hints[i]:
            queue="related_or_lexical_hint_review"
        elif result["next_gate"]=="human_validation_only":
            queue="human_evidence_review_only"
        else:
            queue="evidence_needed"
        if result["next_gate"]!="human_validation_only" and not needed:
            needed.append("prior_intake_gate_not_ready")
        result["curation_review"]={"queue":queue,"needs":sorted(set(needed)),"conflicts":conflicts,
            "lexical_title_hints":hints[i],"basis":"declarations_only_no_media_or_external_verification",
            "owner_decision":"not_inferred","public_submit_authorized":False}
        if queue!="human_evidence_review_only":result["next_gate"]="hold_private_evidence"
        tally[queue]+=1
    return {"schema":SCHEMA,"counts":dict(sorted(tally.items())),"lexical_comparison":near_status,
            "identity_inferred_from_title":False,"public_submit_authorized":False,"media_opened":False}