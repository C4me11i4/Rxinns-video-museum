#!/usr/bin/env python3
"""Cyber Museum metadata-only triage: conservative duplicate hints, optional public oEmbed.
No media, login, repository mutation, code execution, or arbitrary URL fetching."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import posixpath
import re
import sys
import time
import unicodedata
from urllib.parse import urlsplit, unquote, parse_qs, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

BJ = timezone(timedelta(hours=8))
VIDEO_EXTS = {".mp4",".mkv",".webm",".mov",".avi",".wmv",".flv",".m4v",".mpg",".mpeg",".3gp",".ts",".ogv"}
MEDIA_EXTS = VIDEO_EXTS | {".wav",".mp3",".flac",".ogg",".m4a",".jpg",".jpeg",".png",".gif",".svg",".pdf",".rar",".zip",".7z"}
URL_RE = re.compile(r"https?://[^\s<>\"\u3000，。；、）】》]+", re.I)
# regex strips trailing punctuation while preserving query parameter and %-encoding
YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
NICO_ID = re.compile(r"^(?:sm|nm|so)\d+$", re.I)
BARE_HASH = {"sha256": re.compile(r"^[0-9a-f]{64}$",re.I),
             "raw_sha1": re.compile(r"^[0-9a-f]{40}$",re.I),
             "git_blob_sha1": re.compile(r"^[0-9a-f]{40}$",re.I)}
TRACKING = {"utm_source","utm_medium","utm_campaign","utm_content","utm_term","si","feature","spm","spm_id_from","vd_source","fbclid","gclid","ab_channel"}
TITLE_FIELDS = ("片名","本机片名","片名或摘要","题名","title")
REF_FIELDS = ("原题及别名","其他出处与资料","证据链接","交叉证据","来源","当前可查出处","历史原始发布与失传","平台元数据","出处与发行证据","历史与发行核验","证据","来源证据")
SOURCE_FIELDS = ("播放版来源页","现存来源页","来源页","源")
HASH_FIELDS = {"SHA-256":"sha256","本机 SHA256":"sha256","SHA256":"sha256","Git blob SHA1":"git_blob_sha1"}
LABELS = {"exact_media_id":"same-platform-media-ID (verify variant)",
          "exact_same_algorithm_hash":"same fingerprint (algorithm-labelled only)",
          "exact_canonical_url":"same source URL (verify variant)",
          "normalized_title":"similar title/alias (manual)",
          "archive_collection":"same archive collection (not duplicate)",
          "reference_url":"same contextual reference (not duplicate)",
          "title_in_description":"alias mentioned in only descriptive record (manual)"}

def sha256(data): return hashlib.sha256(data).hexdigest()
def normalize(s):
    s = unicodedata.normalize("NFKC", str(s)).casefold()
    return "".join(c for c in s if c.isalnum())
def media_stem(path):
    # support Windows and POSIX snapshot names without assuming actual media paths exist
    name = str(path).replace("\\","/").split("/")[-1]
    stem, ext = posixpath.splitext(name)
    # split archives may have .part1 etc; keep suffix so title is a hint, not identity
    return stem if ext.lower() in MEDIA_EXTS else name
def urls(s):
    for m in URL_RE.finditer(str(s)):
        u=m.group(0).rstrip(".,;:!?]}'")
        while u.endswith(")") and u.count(")")>u.count("("):
            u=u[:-1]
        yield u

def url_keys(url):
    """Canonical identity only for recognized media IDs; archive details are collection hints."""
    try:
        p=urlsplit(str(url).strip())
        if p.scheme not in ("http","https") or p.username or p.password: return []
        host=(p.hostname or "").lower().removeprefix("www.")
        path=unquote(p.path)
        parts=[s for s in path.split("/") if s]
        query=parse_qs(p.query)
    except Exception:
        return []
    if not host: return []
    if host in {"youtube.com","m.youtube.com","music.youtube.com","youtu.be","youtube-nocookie.com"}:
        ident = parts[0] if host=="youtu.be" and parts else (
            query.get("v",[""])[0] or (parts[1] if len(parts)>1 and parts[0] in {"embed","shorts","live","v"} else ""))
        if YT_ID.fullmatch(ident): return [("media_id","youtube:"+ident)]
    if host in {"nicovideo.jp","nico.ms","sp.nicovideo.jp","nicovideo.jp"}:
        ident=next((x.lower() for x in parts if NICO_ID.fullmatch(x)),None)
        if ident: return [("media_id","nico:"+ident)]
    if host in {"vimeo.com","player.vimeo.com"}:
        ident=next((x for x in reversed(parts) if x.isdigit()),None)
        if ident: return [("media_id","vimeo:"+ident)]
    if host in {"bilibili.com","m.bilibili.com"}:
        if len(parts)>1 and parts[0]=="video":
            ident=parts[1]
            if re.fullmatch(r"(?:BV[0-9A-Za-z]+|av\d+)",ident):
                # BV case-sensitive, part p is part of identity
                return [("media_id","bili:"+ident+":"+query.get("p",["1"])[0])]
    if host in {"archive.org","ia801500.us.archive.org"} and len(parts)>1:
        if parts[0] in {"details","download","metadata"}:
            av=[("archive_collection","ia:"+parts[1])]
            if parts[0]=="download" and len(parts)>2:
                av.append(("media_id","ia-file:"+parts[1]+"/"+"/".join(parts[2:])))
            return av
    # Wayback links preserve a distinct snapshot/capture URL; known inner source ID
    # is contextual only, not equated to the archived bitstream.
    q=[(k,v) for k in sorted(query) if k.lower() not in TRACKING for v in sorted(query[k])]
    return [("url","https://"+host+path.rstrip("/")+(("?"+urlencode(q)) if q else ""))]

def safe_hash(kind,value):
    value=str(value).strip().lower()
    return value if kind in BARE_HASH and BARE_HASH[kind].fullmatch(value) else None

def read_text_file(path):
    raw=path.read_bytes()
    return raw.decode("utf-8-sig"),sha256(raw)

EVIDENCE_URL_FIELDS = ("source_urls", "rights_evidence_urls", "loss_evidence_urls",
                       "provenance_evidence_urls", "audio_evidence_urls")
OPTIONAL_URL_FIELDS = ("reference_urls",)
STATUS_FIELDS = ("rights_status", "loss_status", "provenance_status", "audio_rights_status")


def _citation_string(value):
    """Syntax only. Never read, authenticate or infer the contents of an evidence URL."""
    return (isinstance(value, str) and bool(value) and
            not any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value)
            and bool(url_keys(value)))


def candidate_fields(raw):
    """Normalize safely for indexing while preserving reasons not to advance this row.

    Bad shapes never substitute dictionary keys, numbers or free text for evidence.
    Keep well-shaped pieces for duplicate hints even if the row must be reviewed privately.
    """
    clean = dict(raw)
    errors = []
    for field in EVIDENCE_URL_FIELDS + OPTIONAL_URL_FIELDS + ("aliases",):
        if field not in raw:
            continue
        vals = raw[field]
        if not isinstance(vals, list):
            errors.append(field + ":expected_list")
            clean[field] = []
            continue
        valid = (lambda x: isinstance(x, str) and bool(x.strip())) if field == "aliases" else _citation_string
        clean[field] = [x for x in vals if valid(x)]
        if len(clean[field]) != len(vals):
            errors.append(field + ":invalid_item")
    if "hashes" in raw:
        values = raw["hashes"]
        if not isinstance(values, dict):
            errors.append("hashes:expected_object")
            clean["hashes"] = {}
        else:
            clean["hashes"] = {algorithm: digest for algorithm, digest in values.items()
                               if isinstance(digest, str) and safe_hash(algorithm, digest)}
            if len(clean["hashes"]) != len(values):
                errors.append("hashes:invalid_algorithm_or_digest")
    for field in STATUS_FIELDS:
        if field in raw and not isinstance(raw[field], str):
            clean[field] = "unknown"
            errors.append(field + ":expected_string")
    return clean, errors


def validate_identities(cases):
    if not isinstance(cases, list):
        raise ValueError("Candidate input must be a JSON array")
    seen = set()
    for i, raw in enumerate(cases):
        if not isinstance(raw, dict):
            raise ValueError(f"Candidate row {i+1}: expected object")
        id_ = raw.get("id")
        title = raw.get("title")
        if (type(id_) not in (int, str) or (isinstance(id_, str) and not id_.strip())
                or not isinstance(title, str) or not title.strip()):
            raise ValueError(f"Candidate row {i+1}: missing valid id/title")
        # JSON integer 1 and string "1" must not produce indistinguishable queue IDs.
        if str(id_) in seen:
            raise ValueError(f"Candidate row {i+1}: duplicate input IDs")
        seen.add(str(id_))


def museum_fit(candidate):
    """Triage explicit declarations; no subject/title inference or automatic acceptance."""
    record = candidate.get("museum_fit")
    if not isinstance(record, dict):
        record = {}
    reasons = []
    def review_field(key, acceptable, excluded, reject_code):
        value = record.get(key)
        if isinstance(value, str) and value in excluded:
            reasons.append(reject_code)
            return "out_of_scope"
        if value != acceptable:
            reasons.append(key + "_unknown")
            return "unknown"
        return "documented"
    meme = review_field("meme_status", "documented", {"unrelated"}, "not_an_internet_meme")
    creator = review_field("creator_original", "documented_unavailable",
                           {"available_from_creator"}, "creator_original_available")
    # Citations must be explicitly bound to the relevant question. Merely being a
    # mirror, a collection link, a failed request or a keyword is not a decision.
    for key, status in (("meme_evidence_urls", meme), ("creator_evidence_urls", creator)):
        values = record.get(key)
        if status == "documented" and not (
                isinstance(values, list) and any(isinstance(v, str) and
                    _citation_string(v) for v in values)):
            reasons.append(key + "_missing")
    if "out_of_scope" in (meme, creator):
        tier = "declared_outside_scope"
    elif reasons:
        tier = "insufficient_fit_evidence"
    else:
        tier = "fit_claims_for_human_review"
    return {"status": tier, "reasons": reasons,
            "basis": "declared_metadata_only_not_independently_verified",
            "owner_acceptance_inferred": False}

SNAPSHOT_SCOPES = {"catalog": {"csv", "tree"}, "contribution_files": {"pr", "tree"}}

def _day(value):
    try:
        return isinstance(value, str) and datetime.strptime(value,"%Y-%m-%d").date().isoformat() == value
    except ValueError:
        return False

def snapshot_coverage(as_of, sources):
    """Check declared offline coverage, not the truth or freshness of remote records."""
    reasons = []
    scopes = set()
    if not _day(as_of):
        reasons.append("comparison_date_missing_or_invalid")
    if not sources:
        reasons.append("no_snapshot_sources")
    for i, src in enumerate(sources):
        cov = src.get("coverage")
        # Supplemental notes/indices remain useful as hints; they cannot attest to
        # both the holding catalogue and every current contribution file list.
        if cov is None:
            if src.get("kind") == "tree" and src.get("truncated") is not False:
                reasons.append(f"input_{i}:tree_incomplete_or_unknown")
            continue
        if not isinstance(cov, dict) or not isinstance(cov.get("scope"), str):
            reasons.append(f"input_{i}:invalid_coverage")
            continue
        scope = cov["scope"]
        if scope not in SNAPSHOT_SCOPES or src.get("kind") not in SNAPSHOT_SCOPES[scope]:
            reasons.append(f"input_{i}:scope_kind_mismatch")
            continue
        problems = []
        if cov.get("complete") is not True: problems.append("pagination_unconfirmed")
        if not _day(cov.get("captured_on")) or cov["captured_on"] != as_of:
            problems.append("not_same_declared_date")
        count = cov.get("indexed_rows")
        if type(count) is not int or count < 0 or count != src.get("records"):
            problems.append("indexed_row_count_mismatch")
        if src.get("kind") == "tree" and src.get("truncated") is not False:
            problems.append("tree_incomplete_or_unknown")
        if not problems:
            scopes.add(scope)
        reasons.extend(f"input_{i}:" + item for item in problems)
    reasons.extend("missing_covered_scope:" + x for x in sorted(set(SNAPSHOT_SCOPES)-scopes))
    return {"status": "claims_for_declared_date_only" if not reasons else "insufficient_snapshot_coverage",
            "as_of": as_of if _day(as_of) else None, "coverage_reasons": reasons,
            "live_repository_checked": False}

class Index:
    def __init__(self):
        self.rows=[]
        self.keys=defaultdict(list)
        self.sources=[]
        self.snapshot = snapshot_coverage(None, [])
    def add_key(self,row_id,kind,key):
        if key and row_id not in self.keys[(kind,key)]:
            self.keys[(kind,key)].append(row_id)
    def add_row(self,source,identifier,title,fields=None,paths=(),hashes=None,srcs=(),refs=()):
        row_id=len(self.rows)
        self.rows.append({"source":source,"record":str(identifier),"title":str(title)})
        for t in [title,*paths]:
            norm=normalize(media_stem(t) if t in paths else t)
            if len(norm)>=3: self.add_key(row_id,"title",norm)
        # title aliases only if explicit field; avoid auto-splitting prose
        if fields and fields.get("原题及别名"):
            for a in re.split(r"[;\n；|]",fields["原题及别名"]):
                n=normalize(a)
                if len(n)>=3: self.add_key(row_id,"title",n)
        for v in srcs:
            for u in urls(v):
                for typ,key in url_keys(u): self.add_key(row_id,typ,key)
        for v in refs:
            for u in urls(v):
                for typ,key in url_keys(u):
                    self.add_key(row_id,"reference:"+typ,key)
        for k,v in (hashes or {}).items():
            h=safe_hash(k,v)
            if h: self.add_key(row_id,"hash:"+k,h)
    def load_csv(self,path,label):
        txt,digest=read_text_file(path)
        rs=list(csv.DictReader(txt.splitlines(keepends=True)))
        if not rs or not any(k in rs[0] for k in TITLE_FIELDS):
            raise ValueError("No known title column in "+label)
        for i,d in enumerate(rs,1):
            title=next((d.get(k,"") for k in TITLE_FIELDS if d.get(k)),"")
            ident=next((d.get(k,"") for k in ("稳定编号","记录号","条目号","馆藏号","馆号","序号") if d.get(k)),i)
            hs={v:d.get(k,"") for k,v in HASH_FIELDS.items() if d.get(k)}
            srcs=[d[k] for k in SOURCE_FIELDS if d.get(k)]
            refs=[d[k] for k in REF_FIELDS if d.get(k)]
            self.add_row(label,ident,title,fields=d,paths=[d[k] for k in ("相对路径","本地片路径（仅审阅）") if d.get(k)],hashes=hs,srcs=srcs,refs=refs)
        self.sources.append({"source":label,"records":len(rs),"metadata_sha256":digest})
    def load_tree(self,path,label):
        txt,digest=read_text_file(path)
        data=json.loads(txt)
        if not isinstance(data, dict) or not isinstance(data.get("tree"), list):
            raise ValueError("Git tree snapshot missing its file list: "+label)
        n=0
        for r in data["tree"]:
            name=r.get("path","")
            if r.get("type")!="blob" or posixpath.splitext(name)[1].lower() not in MEDIA_EXTS: continue
            self.add_row(label,r.get("sha",""),media_stem(name),paths=[name],hashes={"git_blob_sha1":r.get("sha","")})
            n+=1
        self.sources.append({"source":label,"records":n,"metadata_sha256":digest,"snapshot_tree_sha":data.get("sha",""),"truncated":data.get("truncated")})
    def load_pr(self,path,label):
        txt,digest=read_text_file(path)
        data=json.loads(txt)
        if not isinstance(data, list) or not all(isinstance(r,dict) and
                isinstance(r.get("filename"),str) and r["filename"].strip() for r in data):
            raise ValueError("PR file snapshot must be a list of named files: "+label)
        for r in data:
            name=r.get("filename","")
            # intentionally retain prior removed/renamed files as history hints
            self.add_row(label,r.get("status",""),media_stem(name),paths=[name,r.get("previous_filename") or ""],
                         hashes={"git_blob_sha1":r.get("sha","")})
        self.sources.append({"source":label,"records":len(data),"metadata_sha256":digest})
    def load_pr_index(self,path,label):
        txt,digest=read_text_file(path)
        data=json.loads(txt)
        for r in data:
            self.add_row(label,r.get("number",""),r.get("title",""),refs=[r.get("description") or ""])
        self.sources.append({"source":label,"records":len(data),"metadata_sha256":digest})
    def load_md(self,path,label):
        # Supplemental notes are contextual evidence. Do not parse arbitrary embedded instructions.
        txt,digest=read_text_file(path)
        self.add_row(label,"notes",path.stem,refs=[txt])
        self.sources.append({"source":label,"records":1,"metadata_sha256":digest})
    def check(self,candidate):
        candidate, schema_errors = candidate_fields(candidate)
        hits=defaultdict(set)
        def hit(kind,key,reason):
            for rid in self.keys.get((kind,key),[]):
                hits[rid].add(reason)
        for t in [candidate.get("title",""),*(candidate.get("aliases") or [])]:
            n=normalize(t)
            if len(n)>=3: hit("title",n,"normalized_title")
            # Family/title-prefix heuristic is advisory only. Requires nontrivial alias length.
            has_cjk=any("\u3400"<=c<="\u9fff" for c in n)
            if len(n)>=(4 if has_cjk else 6):
                for (typ,key),rids in self.keys.items():
                    if typ=="title" and len(key)>=(4 if has_cjk else 6) and (key.startswith(n) or n.startswith(key)) and key!=n:
                        for rid in rids: hits[rid].add("normalized_title")
        for u in candidate.get("source_urls",[]):
            for typ,key in url_keys(u):
                reason={"media_id":"exact_media_id","archive_collection":"archive_collection","url":"exact_canonical_url"}[typ]
                hit(typ,key,reason)
                hit("reference:"+typ,key,"reference_url")
        for u in candidate.get("reference_urls",[]):
            for typ,key in url_keys(u):
                hit(typ,key,"reference_url")
                hit("reference:"+typ,key,"reference_url")
        for typ,val in candidate.get("hashes",{}).items():
            h=safe_hash(typ,val)
            if h: hit("hash:"+typ,h,"exact_same_algorithm_hash")
        res=[]
        for rid,reasons in sorted(hits.items()):
            res.append({**self.rows[rid],"reasons":sorted(reasons)})
        hard={"exact_media_id","exact_same_algorithm_hash"}
        advisory={"normalized_title","exact_canonical_url"}
        tier="same_identity_review" if any(hard.intersection(r["reasons"]) for r in res) else (
             "likely_related_review" if any(advisory.intersection(r["reasons"]) for r in res) else (
             "context_only_review" if res else "no_metadata_match"))
        rights=candidate.get("rights_status","unknown")
        loss=candidate.get("loss_status","unknown")
        provenance=candidate.get("provenance_status","unknown")
        # manual annotations never result in public or automatic action.
        missing=[k for k in EVIDENCE_URL_FIELDS if not candidate.get(k,[])]
        fit = museum_fit(candidate)
        eligible=(not schema_errors and self.snapshot["status"] == "claims_for_declared_date_only" and
                  fit["status"] == "fit_claims_for_human_review" and not missing and tier=="no_metadata_match" and rights=="exact_version_verified" and
                  loss=="documented" and provenance=="documented" and
                  candidate.get("audio_rights_status") in {"exact_version_verified","documented_silent"})
        return {"id":candidate["id"],"title":candidate["title"],"duplicate_triage":tier,
                "input_errors":schema_errors, "snapshot_status":self.snapshot["status"], "museum_fit":fit, "potential_matches":res,"rights_status":rights,"loss_status":loss,
                "provenance_status":provenance,"missing_evidence_url_fields":missing,
                "audio_rights_status":candidate.get("audio_rights_status","unknown"),
                "next_gate":"human_validation_only" if eligible else "hold_private_evidence",
                "public_submit_authorized":False,"media_fetched":False}

def batch_identity_review(cases):
    """Group independent *direct* evidence within this submission, without pairwise expansion.

    A group is a review hint, never a merge verdict. Shared titles, references, generic
    URLs and collection IDs have no precise identity semantics here. Overlapping groups
    deliberately remain separate (A--B and B--C is not evidence of A--C).
    """
    by_key = defaultdict(set)
    for i, case in enumerate(cases):
        case, _ = candidate_fields(case)
        for url in case.get("source_urls", []):
            for kind, key in url_keys(url):
                if kind == "media_id":
                    by_key[("platform_media_id", key)].add(i)
        for kind, value in case.get("hashes", {}).items():
            digest = safe_hash(kind, value)
            if digest:
                by_key[("hash:" + kind, digest)].add(i)
    groups = []
    refs = [[] for _ in cases]
    by_members = {}
    for (reason, _), indices in sorted(by_key.items()):
        if len(indices) < 2:
            continue
        members = tuple(sorted(indices))
        group = by_members.get(members)
        if group is None:
            ident = "batch-%04d" % (len(groups) + 1)
            group = {"group_id": ident, "reasons": [], "candidate_ids": [cases[i]["id"] for i in members]}
            by_members[members] = group
            groups.append(group)
            for i in members:
                refs[i].append(ident)
        if reason not in group["reasons"]:
            group["reasons"].append(reason)
    return groups, refs


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def probe_youtube(url, timeout=7):
    ident=next((k.removeprefix("youtube:") for t,k in url_keys(url) if t=="media_id" and k.startswith("youtube:")),None)
    if not ident: return None
    endpoint="https://www.youtube.com/oembed?"+urlencode({"format":"json","url":"https://www.youtube.com/watch?v="+ident})
    res={"id":ident,"checked_at":datetime.now(BJ).isoformat(),"endpoint_type":"YouTube public oEmbed","media_fetched":False}
    try:
        opener=build_opener(NoRedirect)
        request=Request(endpoint,headers={"User-Agent":"Metadata-only archival review/1.0","Accept":"application/json"})
        with opener.open(request,timeout=timeout) as r:
            data=r.read(65537)
            if len(data)>65536: raise ValueError("metadata response too large")
            j=json.loads(data)
            # only public title and channel; no thumbnail or embed markup fetched/executed.
            return {**res,"http":r.status,"title":j.get("title"),"author":j.get("author_name"),
                    "meaning":"public oEmbed metadata returned; neither playback nor rights checked"}
    except HTTPError as e:
        return {**res,"http":e.code,"meaning":"oEmbed unavailable/restricted; not proof of deletion"}
    except (URLError, ValueError, TimeoutError, OSError) as e:
        return {**res,"http":None,"meaning":"unverified network/parser error","error_class":type(e).__name__}

def main(argv=None):
    p=argparse.ArgumentParser()
    p.add_argument("--config",required=True,type=Path)
    p.add_argument("--candidates",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path,help="write NEW JSON only")
    p.add_argument("--review-queue",action="store_true",help="opt-in strict declaration queue; offline only")
    p.add_argument("--probe-youtube",action="store_true",help="optional public metadata only")
    p.add_argument("--probe-limit",type=int,default=8)
    args=p.parse_args(argv)
    if args.review_queue and args.probe_youtube: p.error("--review-queue is offline only")
    if args.output.exists(): raise SystemExit("Output already exists; no overwrite")
    if not 0<=args.probe_limit<=20: raise SystemExit("probe-limit must be 0..20")
    cfg=json.loads(args.config.read_text(encoding="utf-8-sig"))
    root=args.config.parent
    idx=Index()
    for rec in cfg["inputs"]:
        f=Path(rec["path"])
        if not f.is_absolute(): f=root/f
        method={"csv":idx.load_csv,"tree":idx.load_tree,"pr":idx.load_pr,"pr_index":idx.load_pr_index,"md":idx.load_md}.get(rec["kind"])
        if method is None: raise ValueError("invalid input kind")
        method(f,rec["label"])
        idx.sources[-1]["kind"] = rec["kind"]
        idx.sources[-1]["coverage"] = rec.get("coverage")
    idx.snapshot = snapshot_coverage(cfg.get("as_of"), idx.sources)
    cases=json.loads(args.candidates.read_text(encoding="utf-8-sig"))
    try:
        validate_identities(cases)
    except ValueError as e:
        raise SystemExit(str(e))
    results=[idx.check(c) for c in cases]
    batch_groups, refs = batch_identity_review(cases)
    for result, group_ids in zip(results, refs):
        result["batch_identity_group_ids"] = group_ids
        if group_ids:
            result["next_gate"] = "hold_private_evidence"
    queue=None
    if args.review_queue:
        from review_queue import review_queue
        queue=review_queue(cases,results,normalize,_citation_string)
    probes=[]
    if args.probe_youtube:
        seen=set()
        for c in cases:
            c, schema_errors = candidate_fields(c)
            if schema_errors:
                continue
            for u in c.get("source_urls",[]):
                k=next((k for t,k in url_keys(u) if t=="media_id" and k.startswith("youtube:")),None)
                if not k or k in seen or len(probes)>=args.probe_limit: continue
                seen.add(k)
                probe=probe_youtube(u)
                if probe:
                    probes.append(probe)
                    time.sleep(.2)
    report={"checked_at":datetime.now(BJ).isoformat(),"scope":"metadata-only, saved snapshots; no media hash recalculation or perceptual comparison",
            "batch_identity_groups":batch_groups, "snapshot":idx.snapshot, "sources":idx.sources,"indexed_records":len(idx.rows),
            "counts":dict(Counter(r["duplicate_triage"] for r in results)),
            "next_gate_counts":dict(Counter(r["next_gate"] for r in results)),
            "results":results,"public_metadata_probes":probes}
    if queue is not None: report["review_queue"]=queue
    # exclusive create; never overwrite.
    with args.output.open("x",encoding="utf-8") as f: json.dump(report,f,ensure_ascii=False,indent=2)
    print(json.dumps({"indexed_records":len(idx.rows),"counts":report["counts"],"probe_count":len(probes),"output":str(args.output)},ensure_ascii=False))

if __name__=="__main__": main()
